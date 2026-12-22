// A tiny part of the invented Greenhouse Guardian project. It contains one mistake on purpose.

export function valveState(moisture, threshold = 30) {
  return moisture < threshold ? "open" : "closed";
}

export function parseReading({ temperature = null, moisture }) {
  if (moisture < 0) throw new RangeError("Moisture cannot be negative");
  return { temperature, moisture }; // The mistake: the timestamp from test TC-02 is missing.
}
