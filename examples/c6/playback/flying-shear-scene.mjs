import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { CutHistory } from './shear-state.mjs';

// Original code-native geometry. All moving transforms depend only on native feedback.
export function createFlyingShear(element) {
  const scale=3, scene=new THREE.Scene();
  scene.background=new THREE.Color('#dce7f2');
  const renderer=new THREE.WebGLRenderer({antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
  renderer.outputColorSpace=THREE.SRGBColorSpace;
  element.prepend(renderer.domElement);
  renderer.domElement.setAttribute('aria-label','原创飞剪：送料、小车和切刀由三根原生轴实际反馈驱动');
  const camera=new THREE.OrthographicCamera(-600,600,330,-330,1,4000);
  const controls=new OrbitControls(camera,renderer.domElement);
  controls.minZoom=.6;controls.maxZoom=3;controls.enableDamping=false;
  const mat=Object.fromEntries(Object.entries({blue:0x315e87,steel:0x9eafbe,dark:0x2b3b4a,
    teal:0x008c95,stock:0xf1ad42,knife:0x657d91,bolt:0x506373,white:0xe9f0f5})
    .map(([key,color])=>[key,new THREE.MeshStandardMaterial({color,metalness:key==='stock'?.25:.55,roughness:.4})]));
  function box(parent,x,y,z,w,h,d,material) {
    const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),mat[material]);m.position.set(x,y,z);
    m.castShadow=m.receiveShadow=true;parent.add(m);return m;
  }
  function cylinder(parent,x,y,z,r,length,material) {
    const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r,length,24),mat[material]);
    m.rotation.x=Math.PI/2;m.position.set(x,y,z);m.castShadow=m.receiveShadow=true;parent.add(m);return m;
  }
  scene.add(new THREE.HemisphereLight(0xffffff,0x718599,3));
  const light=new THREE.DirectionalLight(0xffffff,3);light.position.set(-300,800,500);light.castShadow=true;
  Object.assign(light.shadow.camera,{left:-800,right:800,top:600,bottom:-600,near:1,far:1800});
  light.shadow.mapSize.set(2048,2048);light.shadow.bias=-.001;scene.add(light);
  const floor=new THREE.Mesh(new THREE.PlaneGeometry(2400,1800),new THREE.ShadowMaterial({opacity:.14}));
  floor.rotation.x=-Math.PI/2;floor.position.y=-75;floor.receiveShadow=true;scene.add(floor);
  const grid=new THREE.GridHelper(2200,44,0xb4c5d5,0xc9d6e3);grid.position.set(100,-75.2,0);scene.add(grid);

  for(const z of [-77,77]) {
    box(scene,105,25,z,1080,22,15,'blue');
    box(scene,105,39,z,1080,5,13,'steel');
    for(const x of [-375,-80,270,600]) {
      box(scene,x,-21,z,18,82,18,'steel');
      cylinder(scene,x,-65,z,14,23,'dark');
    }
    for(let x=-400;x<640;x+=45)box(scene,x,28,z+Math.sign(z)*8,5,5,3,'bolt');
  }
  for(const x of [-375,-80,270,600])box(scene,x,-34,0,13,10,150,'steel');
  const rollers=[];
  for(let x=-405;x<650;x+=29) {
    const group=new THREE.Group();group.position.set(x,69,0);scene.add(group);
    cylinder(group,0,0,0,10,145,'steel');
    box(group,8,0,0,2,2,148,'dark');rollers.push(group);
  }
  // Carriage rails flank the feed line; both portal and lower die travel together.
  for(const z of [-107,107]) {
    box(scene,135,20,z,365,15,25,'dark');box(scene,135,31,z,355,7,15,'steel');
    for(const x of [-38,308])box(scene,x,29,z,20,29,35,'blue');
  }
  const carriage=new THREE.Group();scene.add(carriage);
  for(const z of [-107,107]) {
    box(carriage,0,46,z,40,23,36,'teal');
    box(carriage,0,104,z,27,103,28,'steel');
    box(carriage,0,157,z,35,18,32,'teal');
    for(const x of [-11,11])box(carriage,x,59,z,4,2,4,'bolt');
  }
  box(carriage,0,166,0,36,20,242,'teal');
  box(carriage,0,135,0,18,7,175,'dark');
  box(carriage,0,48,0,36,16,215,'teal');
  box(carriage,0,77,0,28,6,64,'dark');
  box(carriage,-4,81,0,4,2,62,'steel');box(carriage,4,81,0,4,2,62,'steel');
  for(const z of [-65,65])box(carriage,0,126,z,8,56,6,'steel');
  const knife=new THREE.Group();carriage.add(knife);
  box(knife,0,132,0,16,13,145,'teal');
  box(knife,0,117,0,5,26,66,'knife');
  box(knife,0,104.5,0,1,1,66,'white');
  cylinder(carriage,0,187,0,14,28,'dark');
  const syncLight=box(carriage,19,167,74,2,10,18,'white');
  syncLight.material=new THREE.MeshStandardMaterial({color:0xa4bcc5,roughness:.4});

  // Each seam is a confirmed material coordinate. Pieces translate only by FeedActual.
  const history=new CutHistory(), stock=[];
  for(let i=0;i<10;i++)stock.push(box(scene,0,84,0,1,8,56,'stock'));
  const seams=[];
  for(let i=0;i<8;i++)seams.push(box(scene,0,84,0,1.2,8.5,57,'teal'));
  // Printed registration marks make continuous feed visible without simulating a sensor.
  const marks=[];
  for(let i=-4;i<=6;i++)marks.push({index:i,mesh:box(scene,0,88.15,19,3,.3,9,'dark')});
  let top=false;
  function projection() {
    const {width,height}=element.getBoundingClientRect(), aspect=width/height;
    const half=Math.max(top?230:310,(top?600:510)/aspect);
    Object.assign(camera,{left:-half*aspect,right:half*aspect,top:half,bottom:-half});
    camera.updateProjectionMatrix();renderer.setSize(width,height);
  }
  function view(isTop=false) {
    top=isTop;camera.zoom=1;controls.target.set(105,65,0);camera.up.set(0,1,0);
    camera.position.set(...(top?[105,1100,.1]:[820,600,920]));camera.lookAt(controls.target);
    projection();controls.update();
  }
  function update(frame) {
    const s=frame.state;history.accept(frame);
    carriage.position.x=s.CarriageActual*scale;knife.position.y=-s.KnifeActual*scale;
    for(const roller of rollers)roller.rotation.z=-s.FeedActual*scale/10;
    syncLight.material.color.set(s.Synchronized?0x02c2a0:0x8eabb7);
    syncLight.material.emissive.set(s.Synchronized?0x006b58:0x000000);
    const cuts=history.worldBoundaries(s.FeedActual).map(x=>x*scale).filter(x=>x>-420&&x<650).sort((a,b)=>a-b);
    const edges=[-420,...cuts,650];
    for(const m of stock)m.visible=false;for(const m of seams)m.visible=false;
    for(let i=0;i<edges.length-1;i++) {
      const left=edges[i]+(i?1.2:0), right=edges[i+1]-(i<edges.length-2?1.2:0);
      const m=stock[i];m.visible=right>left;m.scale.x=Math.max(.001,right-left);m.position.x=(left+right)/2;
    }
    cuts.forEach((x,i)=>{seams[i].visible=true;seams[i].position.x=x;});
    const offset=((s.FeedActual%40)+40)%40*scale;
    for(const {index,mesh} of marks) {
      const x=index*40*scale+offset;mesh.position.x=x;
      mesh.visible=x>-420&&x<650&&!cuts.some(c=>Math.abs(c-x)<3);
    }
    Object.assign(renderer.domElement.dataset,{feed:String(s.FeedActual),carriage:String(s.CarriageActual),
      knife:String(s.KnifeActual),carriageWorld:String(carriage.position.x),knifeWorld:String(knife.position.y),
      materialOffsetWorld:String(offset),sequence:String(frame.sequence),session:frame.session,
      cutCount:String(s.CutCount),cutBoundaries:JSON.stringify(cuts.map(x=>x/scale))});
  }
  new ResizeObserver(projection).observe(element);view();
  renderer.setAnimationLoop(()=>renderer.render(scene,camera));
  return {update,view};
}
