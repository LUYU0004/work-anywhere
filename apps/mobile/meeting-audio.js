// Downsample to 16 kHz mono PCM. No recordings are written to browser storage.
class MeetingAudio extends AudioWorkletProcessor {
  constructor(){super();this.sum=0;this.count=0;this.phase=0;this.samples=[];}
  process(inputs){
    const input=inputs[0]?.[0];if(!input)return true;
    for(const value of input){
      this.sum+=value;this.count++;this.phase+=16000;
      if(this.phase>=sampleRate){
        const v=Math.max(-1,Math.min(1,this.sum/this.count));
        this.samples.push(Math.round(v*(v<0?32768:32767)));
        this.phase-=sampleRate;this.sum=0;this.count=0;
        if(this.samples.length===6400){
          const buffer=new ArrayBuffer(12800),view=new DataView(buffer);
          this.samples.forEach((x,i)=>view.setInt16(i*2,x,true));
          this.port.postMessage(buffer,[buffer]);this.samples=[];
        }
      }
    }
    return true;
  }
}
registerProcessor('meeting-audio',MeetingAudio);
