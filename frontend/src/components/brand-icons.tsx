import * as React from "react";

/**
 * Marks for the AI engines and data sources this platform actually calls (see the LLM chains in the API
 * settings and the SerpApi integration). Simple original SVG approximations, not the vendors' artwork.
 * Engines the platform does not query get no mark: showing one would imply a measurement we don't make.
 */
export type Provider = "gemini" | "openai" | "groq" | "google" | "serpapi" | "meta" | "qwen";

export const PROVIDER_LABEL: Record<Provider, string> = {
  gemini: "Google Gemini",
  openai: "OpenAI GPT-OSS",
  groq: "Groq",
  google: "Google",
  serpapi: "Google via SerpApi",
  meta: "Meta Llama",
  qwen: "Qwen",
};

/**
 * Map anything provider-shaped to a mark: a provider key ("gemini"), an AI-visibility target ("gemini_search",
 * "groq_oss"), or a "provider:model" string as logged in usage ("groq:openai/gpt-oss-120b"). The model wins over
 * the host, so GPT-OSS served by Groq shows the OpenAI mark. Returns null for engines we don't call.
 */
export function resolveProvider(value: string | null | undefined): Provider | null {
  const s = String(value ?? "").toLowerCase().trim();
  if (!s) return null;
  if (s.includes("gpt-oss") || s === "groq_oss" || s === "openai" || s.startsWith("openai/") || s.includes(":openai/")) return "openai";
  if (s.includes("qwen")) return "qwen";
  if (s.includes("llama") || s === "meta") return "meta";
  if (s.includes("gemini")) return "gemini";
  if (s.includes("serpapi") || s === "serp") return "serpapi";
  if (s === "google" || s.startsWith("google")) return "google";
  if (s.includes("groq")) return "groq";
  return null;
}

type IconProps = { className?: string; mono?: boolean; title?: string };

export function ProviderIcon({
  provider,
  className,
  mono,
  title,
}: {
  provider: Provider | string;
  className?: string;
  /** Single colour (currentColor) instead of brand colours. */
  mono?: boolean;
  title?: string;
}) {
  const p = resolveProvider(provider);
  const props = { className: className ?? "size-4", mono, title: title ?? (p ? PROVIDER_LABEL[p] : undefined) };
  switch (p) {
    case "gemini":
      return <GeminiMark {...props} />;
    case "openai":
      return <OpenAIMark {...props} />;
    case "groq":
      return <GroqMark {...props} />;
    case "google":
    case "serpapi":
      return <GoogleMark {...props} />;
    case "meta":
      return <MetaMark {...props} />;
    case "qwen":
      return <QwenMark {...props} />;
    default:
      // Neutral placeholder for engines without a measurement integration: no brand implied.
      return (
        <svg viewBox="0 0 24 24" className={props.className} aria-hidden={!title} role={title ? "img" : undefined}>
          {title && <title>{title}</title>}
          <circle cx="12" cy="12" r="7.5" fill="none" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.6" strokeDasharray="2.4 2.6" />
        </svg>
      );
  }
}

/** Icon + label, for pills and table cells. */
export function ProviderTag({ provider, label, className }: { provider: string; label?: React.ReactNode; className?: string }) {
  const p = resolveProvider(provider);
  return (
    <span className={["inline-flex min-w-0 items-center gap-1.5", className].filter(Boolean).join(" ")}>
      <ProviderIcon provider={provider} className="size-3.5 shrink-0" />
      <span className="truncate">{label ?? (p ? PROVIDER_LABEL[p] : provider)}</span>
    </span>
  );
}

function Svg({ className, title, children }: { className?: string; title?: string; children: React.ReactNode }) {
  return (
    <svg viewBox="0 0 24 24" className={className} role={title ? "img" : undefined} aria-hidden={title ? undefined : true}>
      {title && <title>{title}</title>}
      {children}
    </svg>
  );
}

function useGradId(prefix: string) {
  return `${prefix}-${React.useId().replace(/:/g, "")}`;
}

/** Four-point sparkle with concave sides, blue to violet to rose. */
export function GeminiMark({ className, mono, title }: IconProps) {
  const id = useGradId("gem");
  return (
    <Svg className={className} title={title}>
      {!mono && (
        <defs>
          <linearGradient id={id} x1="3" y1="20" x2="21" y2="4" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#1f6feb" />
            <stop offset="0.45" stopColor="#5b7cf6" />
            <stop offset="0.75" stopColor="#9a6fd0" />
            <stop offset="1" stopColor="#d9707f" />
          </linearGradient>
        </defs>
      )}
      <path
        d="M12 2.2c.5 5.1 4.7 9.3 9.8 9.8-5.1.5-9.3 4.7-9.8 9.8-.5-5.1-4.7-9.3-9.8-9.8 5.1-.5 9.3-4.7 9.8-9.8Z"
        fill={mono ? "currentColor" : `url(#${id})`}
      />
    </Svg>
  );
}

/** Six interlocking rounded links forming a hexagonal knot. Drawn in ink (follows the text colour). */
export function OpenAIMark({ className, title }: IconProps) {
  return (
    <Svg className={className} title={title}>
      <g fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
        {[0, 60, 120, 180, 240, 300].map((a) => (
          <rect key={a} x="9.7" y="2.4" width="4.6" height="9.2" rx="2.3" transform={`rotate(${a} 12 12) translate(2.3 0)`} />
        ))}
      </g>
    </Svg>
  );
}

/** Rounded "g" stroke; on an orange tile in colour mode. */
export function GroqMark({ className, mono, title }: IconProps) {
  const ink = mono ? "currentColor" : "#ffffff";
  return (
    <Svg className={className} title={title}>
      {!mono && <rect x="1" y="1" width="22" height="22" rx="6" fill="#f55036" />}
      <g fill="none" stroke={ink} strokeWidth="2.3" strokeLinecap="round">
        <circle cx="11.6" cy="10.4" r="4.1" />
        <path d="M15.7 10.4v4.1a4.3 4.3 0 0 1-4.3 4.3h-1.2" />
      </g>
    </Svg>
  );
}

/** Four-colour "G" ring with a crossbar. */
export function GoogleMark({ className, mono, title }: IconProps) {
  const c = (hex: string) => (mono ? "currentColor" : hex);
  return (
    <Svg className={className} title={title}>
      <g fill="none" strokeWidth="3.4">
        <path d="M5.94 8.5A7 7 0 0 1 16.95 7.05" stroke={c("#ea4335")} />
        <path d="M7.05 16.95A7 7 0 0 1 5.94 8.5" stroke={c("#fbbc05")} />
        <path d="M16.95 16.95A7 7 0 0 1 7.05 16.95" stroke={c("#34a853")} />
        <path d="M19 12a7 7 0 0 1-2.05 4.95M12.4 12H19" stroke={c("#4285f4")} />
      </g>
    </Svg>
  );
}

/** Looping infinity ribbon in Meta blue. */
export function MetaMark({ className, mono, title }: IconProps) {
  const id = useGradId("meta");
  return (
    <Svg className={className} title={title}>
      {!mono && (
        <defs>
          <linearGradient id={id} x1="3" y1="12" x2="21" y2="12" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#0064e0" />
            <stop offset="1" stopColor="#0a8bff" />
          </linearGradient>
        </defs>
      )}
      <path
        d="M12 12c-2-3.1-3.4-5-5.4-5S3 9 3 12s1.6 5 3.6 5 3.4-1.9 5.4-5 3.4-5 5.4-5S21 9 21 12s-1.6 5-3.6 5-3.4-1.9-5.4-5Z"
        fill="none"
        stroke={mono ? "currentColor" : `url(#${id})`}
        strokeWidth="2.3"
        strokeLinejoin="round"
      />
    </Svg>
  );
}

/** Hexagon folded into three facets, in indigo-violet. */
export function QwenMark({ className, mono, title }: IconProps) {
  const id = useGradId("qwen");
  const stroke = mono ? "currentColor" : `url(#${id})`;
  return (
    <Svg className={className} title={title}>
      {!mono && (
        <defs>
          <linearGradient id={id} x1="4" y1="3" x2="20" y2="21" gradientUnits="userSpaceOnUse">
            <stop offset="0" stopColor="#7c6cf6" />
            <stop offset="1" stopColor="#4b3fd8" />
          </linearGradient>
        </defs>
      )}
      <g fill="none" stroke={stroke} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round">
        <path d="M12 2.8 20 7.4v9.2l-8 4.6-8-4.6V7.4Z" />
        <path d="M12 12V21.2M12 12l8-4.6M12 12 4 7.4" />
      </g>
    </Svg>
  );
}
