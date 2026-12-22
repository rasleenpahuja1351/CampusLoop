"use client";

import Link from "next/link";
import { useEffect } from "react";

/**
 * Static hosts serve this page for unknown paths. Invite links look like /j/<code>,
 * so forward those to the invite page with the code in the query string.
 */
export default function NotFound() {
  useEffect(() => {
    const m = window.location.pathname.match(/^\/j\/([A-Za-z0-9]+)/);
    if (m) window.location.replace(`/j/?code=${m[1]}`);
  }, []);
  return (
    <div className="mx-auto flex min-h-dvh max-w-[430px] flex-col items-center justify-center gap-3 bg-app p-6 text-center">
      <div className="text-5xl">🍱</div>
      <div className="text-lg font-extrabold">Page not found</div>
      <Link href="/" className="btn-o rounded-2xl px-6 py-3 font-extrabold">
        Back to CampusLoop
      </Link>
    </div>
  );
}
