"use client";

import { AuthProvider } from "@/lib/auth";
import { TourProvider } from "./TourGuide";

export default function Providers({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <TourProvider>{children}</TourProvider>
    </AuthProvider>
  );
}
