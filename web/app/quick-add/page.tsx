"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

export default function QuickAddEntryPage() {
  const router = useRouter();
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = code.trim().replace(/\s+/g, "").toUpperCase();
    if (!clean) {
      setError("Please enter the code shown on your Assessment Device.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const res = await fetch("/api/mobile-upload/resolve-code", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: clean }),
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setError(data.detail?.message || "Invalid or expired code.");
        setLoading(false);
        return;
      }

      const data = await res.json();
      if (data.session_id) {
        // Redirect to token page if returned or check token
        // In resolve-code: let's verify resolve-code returns token
        if (data.token) {
          router.push(`/quick-add/${encodeURIComponent(data.token)}`);
        } else {
          setError("Code accepted. Please scan the QR code directly for full security.");
          setLoading(false);
        }
      }
    } catch {
      setError("Network error. Please try again.");
      setLoading(false);
    }
  };

  return (
    <main className="min-h-screen bg-[#F5F7F2] text-[#18332E] font-sans p-4 flex flex-col items-center justify-center">
      <div className="w-full max-w-md bg-white rounded-2xl p-6 shadow-sm border border-[#DCE4DC] space-y-4">
        <div className="flex items-center gap-2">
          <span className="w-8 h-8 bg-[#E8F1EC] text-[#11634F] rounded-lg flex items-center justify-center text-base font-bold">
            ⚡
          </span>
          <h1 className="font-bold text-lg">Quick Add Questions</h1>
        </div>

        <p className="text-sm text-[#66746D]">
          Enter the code displayed on your Raspberry Pi screen to start adding questions.
        </p>

        {error && (
          <div role="alert" className="bg-[#FFF0ED] border border-[#F3C5BA] rounded-xl p-3 text-sm text-[#9E342D]">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="device-code" className="block text-xs font-semibold text-[#66746D] mb-1">
              Code (e.g. AB7K-2QF)
            </label>
            <input
              id="device-code"
              type="text"
              required
              maxLength={12}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="XXXX-XXXX"
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck="false"
              className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl px-4 py-3 text-lg font-mono tracking-widest text-center text-[#18332E] focus:outline-none focus:border-[#11634F]"
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full min-h-[48px] bg-[#11634F] hover:bg-[#0E5140] text-white font-bold rounded-xl py-3 transition"
          >
            {loading ? "Checking Code..." : "Continue"}
          </button>
        </form>
      </div>
    </main>
  );
}
