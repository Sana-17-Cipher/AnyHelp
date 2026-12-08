"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import QRCode from "qrcode";

export default function PairDisplay() {
  const [pair, setPair] = useState<{ code: string; qr: string }>();
  useEffect(() => {
    const params = new URLSearchParams(location.hash.slice(1));
    const code = params.get("pair");
    const remaining = Number(params.get("expires")) * 1000 - Date.now();
    if (!code || !/^\d{6}$/.test(code) || !Number.isFinite(remaining) || remaining <= 0) return;

    let active = true;
    const timer = setTimeout(() => {
      active = false;
      setPair(undefined);
    }, remaining);
    QRCode.toDataURL(location.origin + "/#pair=" + code, { width: 256 })
      .then((qr) => {
        if (active) setPair({ code, qr });
      })
      .catch(() => {
        if (active) setPair({ code, qr: "" });
      });
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  return (
    <main className="pair-display">
      <section className="card">
        <h1>Pair this laptop</h1>
        {pair ? (
          <>
            <p>On your phone, open ScreenPilot and select Add environment.</p>
            {pair.qr && (
              <Image
                src={pair.qr}
                alt="ScreenPilot pairing QR code"
                width={256}
                height={256}
                unoptimized
              />
            )}
            <p>
              Scan the QR code or enter <strong>{pair.code}</strong>.
            </p>
            <p><a href={"/#pair=" + pair.code}>Open pairing link</a></p>
            <p>The laptop connects automatically after approval when started with the ScreenPilot launcher.</p>
          </>
        ) : (
          <p>
            Restart ScreenPilot to request a fresh code.
          </p>
        )}
      </section>
    </main>
  );
}
