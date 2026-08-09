"use client";

import React, { useRef, useState } from "react";

interface GlassCardProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  isUpdating?: boolean;
}

export default function GlassCard({ children, className = "", isUpdating = false, ...props }: GlassCardProps) {
  const finalClassName = `border border-border bg-surface rounded-none relative ${className.replace('border border-border bg-surface rounded-none', '')}`.trim();

  return (
    <div 
      className={finalClassName}
      {...props}
    >
      {/* Data loading shimmer */}
      {isUpdating && (
        <div className="absolute inset-0 bg-background/50 flex items-center justify-center backdrop-blur-sm z-50">
          <div className="w-6 h-6 border-2 border-black border-t-transparent dark:border-white dark:border-t-transparent rounded-full animate-spin" />
        </div>
      )}
      
      {children}
    </div>
  );
}
