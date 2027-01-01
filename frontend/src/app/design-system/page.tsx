export default function DesignSystem() {
  const swatches = [
    { name: "Raft red", hex: "#D7192D" },
    { name: "Deep red", hex: "#8E0E1C" },
    { name: "Ink", hex: "#2A1215" },
    { name: "Blush", hex: "#FDF1F2" },
    { name: "White", hex: "#FFFFFF" },
  ];
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-raft">Design system</h1>
      <div className="flex flex-wrap gap-4">
        {swatches.map((s) => (
          <div key={s.name} className="text-center">
            <div className="w-20 h-20 rounded-xl border" style={{ background: s.hex }} />
            <div className="text-xs mt-1">{s.name}</div>
            <div className="text-xs text-gray-500">{s.hex}</div>
          </div>
        ))}
      </div>
      <div>
        <h2 className="text-xl font-bold">Poppins Bold 30: headlines and money</h2>
        <p className="text-sm">Poppins Regular 11 to 14: labels and messages</p>
        <p className="text-xs font-light">Poppins Light: supporting lines</p>
      </div>
      <p className="text-xs support">Red marks actions and booked seats. Status is always written too. Touch targets at least 44 px.</p>
    </div>
  );
}