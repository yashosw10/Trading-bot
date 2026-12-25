import React, { useState, useEffect } from 'react';
import Image from 'next/image';

interface CryptoIconProps {
  symbol: string; // e.g., 'BTC/USDT' or 'btc'
  className?: string;
  size?: number;
}

export default function CryptoIcon({ symbol, className = '', size = 24 }: CryptoIconProps) {
  const [hasError, setHasError] = useState(false);
  const [mounted, setMounted] = useState(false);

  // Extract base asset (e.g., 'BTC' from 'BTC/USDT') and lower case it
  const baseAsset = (symbol.split('/')[0] || symbol).toLowerCase();
  
  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    setHasError(false);
  }, [baseAsset]);

  if (!mounted) {
    return (
      <span 
        className={`inline-flex items-center justify-center rounded-full bg-surface-secondary border border-border flex-shrink-0 ${className}`}
        style={{ width: size, height: size }}
      />
    );
  }

  if (hasError) {
    return (
      <span 
        className={`inline-flex items-center justify-center rounded-full bg-surface-secondary border border-border flex-shrink-0 font-bold text-neutral-500 uppercase ${className}`}
        style={{ width: size, height: size, fontSize: Math.max(10, size * 0.45) }}
      >
        {baseAsset.charAt(0)}
      </span>
    );
  }

  return (
    <span 
      className={`relative inline-flex flex-shrink-0 overflow-hidden rounded-full ${className}`}
      style={{ width: size, height: size }}
    >
      <Image
        src={`/icons/${baseAsset}.svg`}
        alt={`${baseAsset} icon`}
        width={size}
        height={size}
        onError={() => setHasError(true)}
        className="object-contain"
        unoptimized
      />
    </span>
  );
}
