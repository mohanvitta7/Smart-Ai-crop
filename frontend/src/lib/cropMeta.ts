// Emoji fallback for each of the 22 dataset crops. To use real photos, drop files named
// <crop>.jpg (e.g. rice.jpg) into frontend/public/crops/ – they are picked up automatically.
export const CROP_EMOJI: Record<string, string> = {
  rice: "🌾", maize: "🌽", chickpea: "🫛", kidneybeans: "🫘", pigeonpeas: "🫛", mothbeans: "🫘",
  mungbean: "🫛", blackgram: "🫘", lentil: "🫘", pomegranate: "🍎", banana: "🍌", mango: "🥭",
  grapes: "🍇", watermelon: "🍉", muskmelon: "🍈", apple: "🍎", orange: "🍊", papaya: "🥭",
  coconut: "🥥", cotton: "☁️", jute: "🌿", coffee: "☕",
};
export const cropTitle = (c: string) => c.charAt(0).toUpperCase() + c.slice(1).replace(/beans$/, " beans").replace(/peas$/, " peas");
export const cropEmoji = (c: string) => CROP_EMOJI[c] ?? "🌱";
