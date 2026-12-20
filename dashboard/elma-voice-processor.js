// AudioWorklet for the ELMA talk card. No persistent storage or network access.
class ElmaVoiceProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new DataView(new ArrayBuffer(2560));
    this.offset = 0;
    this.credit = true;
    this.port.onmessage = () => { this.credit = true; };
  }

  process(inputs) {
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (const sample of samples) {
      const level = Math.max(-1, Math.min(1, sample));
      this.chunk.setInt16(this.offset, Math.round(level * 32767), true);
      this.offset += 2;
      if (this.offset === 2560) {
        // A blocked main thread must not accumulate a recording.
        if (!this.credit) {
          this.port.postMessage(null);
          return false;
        }
        const data = this.chunk.buffer;
        this.port.postMessage(data, [data]);
        this.credit = false;
        this.chunk = new DataView(new ArrayBuffer(2560));
        this.offset = 0;
      }
    }
    return true;
  }
}
registerProcessor("elma-voice", ElmaVoiceProcessor);
