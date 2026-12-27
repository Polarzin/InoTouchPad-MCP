// Replay measured positions only. The host delivers no command or control API.
async function send(path, body) {
  const response = await fetch(path, {method: 'POST', body});
  if (!response.ok) throw new Error(path + ' rejected');
}

async function capture() {
  const {createFlyingShear} = await import('./flying-shear-scene.mjs');
  const {width, height, top, frames, samples, format, machine} = await (await fetch('timeline')).json();
  const box = document.querySelector('main');
  box.style.cssText = 'width:' + width + 'px;height:' + height + 'px;';
  const model = await createFlyingShear(box, machine);
  if (top) model.view(true);
  const canvas = box.querySelector('canvas');
  if (canvas.width !== width || canvas.height !== height) throw new Error('Incorrect canvas size');

  const stamp = document.createElement('canvas');
  stamp.width = width;
  stamp.height = height;
  let at = -1, lastPose, lastBlob;
  for (let index = 0; index < frames.length; ++index) {
    const {sample, valid} = frames[index];
    // Always consume intervening samples. Sampling only at output FPS can lose a cut.
    while (at < sample) model.update(samples[++at]);
    const {state, sequence} = samples[at];
    const d = canvas.dataset;
    if (Number(d.sequence) !== sequence || Number(d.feed) !== state.FeedActual ||
        Number(d.carriageWorld) !== 3 * state.CarriageActual ||
        Number(d.knifeWorld) !== -3 * state.KnifeActual ||
        Number(d.cutCount) !== state.CutCount) throw new Error('Pose mismatch at ' + sequence);
    // A stationary measured pose can reuse the previous image, after the checks above.
    const pose = machine && JSON.stringify([valid, d.feed, d.carriage, d.knife, d.cutBoundaries, state.Synchronized]);
    if (pose && pose === lastPose) {
      await send('frame/' + index, lastBlob);
      continue;
    }
    model.draw();
    let frame = canvas;
    if (!valid) {
      // Do not silently show a frozen pose as live feedback.
      const ctx = stamp.getContext('2d');
      const px = Math.max(14, Math.round(height / 30));
      ctx.drawImage(canvas, 0, 0);
      ctx.fillStyle = '#263642';
      ctx.fillRect(0, height - px * 2.5, width, px * 2.5);
      ctx.font = 'bold ' + px + 'px "Microsoft YaHei", sans-serif';
      ctx.fillStyle = '#ffffff';
      ctx.fillText('反馈失效 · 保持上次位置', px, height - px * 0.9);
      frame = stamp;
    }
    const blob = await new Promise(resolve => frame.toBlob(resolve, 'image/' + format, 0.96));
    if (!blob || blob.type !== 'image/' + format) throw new Error('Canvas export failed');
    await send('frame/' + index, blob);
    if (pose) { lastPose = pose; lastBlob = blob; }
  }
  await send('complete', 'ok');
}

capture().catch(error => send('error', String(error))).finally(() => window.close());
