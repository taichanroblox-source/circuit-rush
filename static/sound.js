// Engine and tyre audio adapted to Circuit Rush's vanilla Three.js runtime.
// Starts only after a user gesture; no audio file downloads required.
export function createEngineSound(){
  const Audio=window.AudioContext||window.webkitAudioContext;
  if(!Audio)return null;
  const ctx=new Audio();
  const master=ctx.createGain();master.gain.value=0.16;master.connect(ctx.destination);
  const filter=ctx.createBiquadFilter();filter.type='lowpass';filter.frequency.value=850;filter.connect(master);
  const engine=ctx.createOscillator();engine.type='sawtooth';const eg=ctx.createGain();eg.gain.value=.25;engine.connect(eg);eg.connect(filter);engine.start();
  const bass=ctx.createOscillator();bass.type='square';const bg=ctx.createGain();bg.gain.value=.12;bass.connect(bg);bg.connect(filter);bass.start();
  const buffer=ctx.createBuffer(1,ctx.sampleRate,ctx.sampleRate),data=buffer.getChannelData(0);
  for(let i=0;i<data.length;i++)data[i]=Math.random()*2-1;
  const noise=ctx.createBufferSource();noise.buffer=buffer;noise.loop=true;
  const band=ctx.createBiquadFilter();band.type='bandpass';band.frequency.value=1700;band.Q.value=3;
  const ng=ctx.createGain();ng.gain.value=0;noise.connect(band);band.connect(ng);ng.connect(master);noise.start();
  const gears=[0,14,26,38,50,62,90];
  return {
    update(speed,throttle,slip){
      if(ctx.state==='suspended')return;
      let gear=1;while(gear<6&&speed>gears[gear])gear++;
      const rpm=.25+.75*Math.min(1,Math.max(0,(speed-gears[gear-1])/(gears[gear]-gears[gear-1])));
      const now=ctx.currentTime,freq=45+rpm*130;
      engine.frequency.setTargetAtTime(freq,now,.05);
      bass.frequency.setTargetAtTime(freq*.5,now,.05);
      eg.gain.setTargetAtTime(.25+(throttle?.33:0),now,.08);
      filter.frequency.setTargetAtTime(500+(throttle?900:0)+rpm*600,now,.08);
      ng.gain.setTargetAtTime(Math.min(.4,Math.max(0,slip-2.5)*.07),now,.08);
    },
    mute(){master.gain.setTargetAtTime(0,ctx.currentTime,.05)},
    unmute(){ctx.resume().catch(()=>{});master.gain.setTargetAtTime(.16,ctx.currentTime,.06)},
    stop(){ctx.close().catch(()=>{})}
  }
}
