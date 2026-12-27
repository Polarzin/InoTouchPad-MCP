// Cut boundaries exist only after a native CutCount increment; no timer predicts a cut.
export class CutHistory {
  constructor() { this.key=null; this.count=0; this.cuts=[]; }
  accept(frame) {
    const s=frame.state, key=`${frame.session}:${s.CommandCount}:${s.PrepareCount}`;
    if(key!==this.key) { this.key=key; this.count=0; this.cuts=[]; }
    if(s.Preparing || s.Prepared) { this.cuts=[]; this.count=s.CutCount; return; }
    if(s.CutCount < this.count) this.cuts=[];
    if(s.CutCount > 0 && s.CutCount !== this.count) {
      // A late subscriber knows only LastCutPosition, not unseen historical cut positions.
      this.cuts.push(s.LastCutPosition);
      this.cuts=this.cuts.slice(-8);
    } else if(s.CutCount > 0 && this.cuts.length) {
      this.cuts[this.cuts.length-1]=s.LastCutPosition;
    }
    this.count=s.CutCount;
  }
  worldBoundaries(feed) { return this.cuts.map(material=>feed-material); }
}

export const phases=['待机 / IDLE','追赶 / CHASE','同速 / SYNC','下切 / DOWN','刀深 / AT DEPTH','回升 / UP','返回 / RETURN'];
export function machineState(s) {
  return s.Error ? `错误 / ERROR ${s.ErrorID}` : s.Preparing ? '回原点 / PREPARING' :
    s.Running ? phases[s.CutState] ?? '运行 / RUNNING' : s.Prepared ? '已准备 / PREPARED' :
    s.Stopped ? '已停止 / STOPPED' : s.Ready ? '已使能 / ENABLED' : '未使能 / DISABLED';
}

export function commandAllowed(name, s) {
  if(!s || s.Error) return false;
  if(name==='enable') return !s.Ready;
  if(name==='prepare') return s.Ready && !s.Running && !s.Preparing;
  if(name==='start') return Boolean(s.Ready && s.Prepared && !s.Running && !s.Preparing);
  if(name==='stop') return s.Running || s.Preparing;
  return false;
}
