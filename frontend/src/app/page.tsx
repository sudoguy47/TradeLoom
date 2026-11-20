"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getToken } from "@/lib/api";
import TradeLoomLogo from "@/components/TradeLoomLogo";

export default function Home() {
  const router = useRouter();

  useEffect(() => {
    const target = getToken() ? "/dashboard" : "/login";
    router.replace(target);
  }, [router]);

  return (
    <div className="min-h-screen bg-[#08090a] flex flex-col items-center justify-center text-[#f7f8f8]">
      <div className="flex flex-col items-center gap-4">
        <TradeLoomLogo size={42} />
        <div className="flex items-center gap-2 text-sm text-[#9297a1] mt-2">
          <div className="w-4 h-4 border-2 border-[#5e6ad2] border-t-transparent rounded-full animate-spin" />
          <span>Redirecting to TradeLoom...</span>
        </div>
      </div>
    </div>
  );
}
