export default function Landing() {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-blush text-center p-6">
      <h1 className="text-4xl font-bold text-raft mb-2">Book the river. Run the day.</h1>
      <p className="support mb-6">OkGhumo operator co-pilot</p>
      <div className="flex gap-3">
        <a href="/login" className="min-h-[44px] px-6 rounded-full bg-raft text-white font-bold flex items-center">Vendor login</a>
        <a href="/login" className="min-h-[44px] px-6 rounded-full border flex items-center">Admin login</a>
      </div>
    </div>
  );
}