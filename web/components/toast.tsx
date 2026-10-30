"use client";
import Link from "next/link";
import React, { useEffect, useState } from "react";

export type ToastType = "success" | "info" | "warning" | "error";

export interface ToastAction {
  label: string;
  href?: string;
  onClick?: () => void;
}

export interface ToastData {
  id: string;
  message: string;
  type: ToastType;
  action?: ToastAction;
}

type ToastListener = (toast: ToastData | null) => void;
const listeners = new Set<ToastListener>();

export function showToast(message: string, type: ToastType = "info", action?: ToastAction) {
  const toast: ToastData = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    message,
    type,
    action,
  };
  for (const listener of listeners) {
    listener(toast);
  }
}

export function useToast() {
  return { showToast };
}

export function ToastBanner() {
  const [activeToast, setActiveToast] = useState<ToastData | null>(null);

  useEffect(() => {
    const handler: ToastListener = (toast) => {
      setActiveToast(toast);
      if (toast) {
        setTimeout(() => {
          setActiveToast((current) => (current?.id === toast.id ? null : current));
        }, 5000);
      }
    };
    listeners.add(handler);
    return () => {
      listeners.delete(handler);
    };
  }, []);

  if (!activeToast) return null;

  return (
    <aside className="toast-container" aria-label="Notifications" aria-live="polite">
      <div
        className={`toast-item toast-${activeToast.type}`}
        role={activeToast.type === "error" ? "alert" : "status"}
      >
        <div className="toast-content">
          <span className="toast-icon" aria-hidden="true">
            {activeToast.type === "success" && "✓"}
            {activeToast.type === "error" && "⚠"}
            {activeToast.type === "warning" && "!"}
            {activeToast.type === "info" && "ℹ"}
          </span>
          <p className="toast-message">{activeToast.message}</p>
        </div>
        {activeToast.action && (
          <div className="toast-action">
            {activeToast.action.href ? (
              <Link
                href={activeToast.action.href}
                onClick={() => setActiveToast(null)}
                className="toast-action-btn"
              >
                {activeToast.action.label}
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => {
                  activeToast.action?.onClick?.();
                  setActiveToast(null);
                }}
                className="toast-action-btn"
              >
                {activeToast.action.label}
              </button>
            )}
          </div>
        )}
        <button
          type="button"
          className="toast-close-btn"
          onClick={() => setActiveToast(null)}
          aria-label="Dismiss notification"
        >
          ✕
        </button>
      </div>
    </aside>
  );
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  return (
    <>
      {children}
      <ToastBanner />
    </>
  );
}
