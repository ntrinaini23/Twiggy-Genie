import {
  ChefHat,
  Coffee,
  Cookie,
  Flame,
  Leaf,
  Pizza,
  Salad,
  Soup,
  UtensilsCrossed,
} from "lucide-react";

interface CuisineStyle {
  bg: string;
  accent: string;
  icon: React.ComponentType<{ className?: string }>;
  patternColor: string;
}

const CUISINE_STYLES: Array<{ match: RegExp; style: CuisineStyle }> = [
  {
    match: /south indian|dosa|idli|udupi|andhra|tamil|kerala/i,
    style: { bg: "from-[#3730A3] via-[#4F46E5] to-[#312E81]", accent: "#E9B872", icon: Leaf, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /north indian|mughlai|punjabi|tandoor|curry|thali/i,
    style: { bg: "from-[#9A3412] via-[#EA580C] to-[#7C2D12]", accent: "#F8D2A3", icon: Flame, patternColor: "rgba(255,255,255,0.09)" },
  },
  {
    match: /biryani|hyderabadi|rice|pulao/i,
    style: { bg: "from-[#854D0E] via-[#CA8A04] to-[#713F12]", accent: "#F6C97D", icon: ChefHat, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /chinese|asian|noodle|thai|momos|indo-chinese/i,
    style: { bg: "from-[#155E75] via-[#0891B2] to-[#164E63]", accent: "#F2A65A", icon: Soup, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /italian|pizza|pasta|continental/i,
    style: { bg: "from-[#4338CA] via-[#6366F1] to-[#3730A3]", accent: "#E88B5D", icon: Pizza, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /dessert|bakery|sweet|ice cream|cake/i,
    style: { bg: "from-[#9D174D] via-[#DB2777] to-[#831843]", accent: "#F7D3B5", icon: Cookie, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /cafe|coffee|tea|beverage|juice/i,
    style: { bg: "from-[#44403C] via-[#78716C] to-[#292524]", accent: "#E6B980", icon: Coffee, patternColor: "rgba(255,255,255,0.08)" },
  },
  {
    match: /healthy|salad|vegan|bowl|jain/i,
    style: { bg: "from-[#166534] via-[#16A34A] to-[#14532D]", accent: "#C5E8D5", icon: Salad, patternColor: "rgba(255,255,255,0.08)" },
  },
];

const DEFAULT_STYLE: CuisineStyle = {
  bg: "from-[#3730A3] via-[#4F46E5] to-[#312E81]",
  accent: "#ECA06C",
  icon: UtensilsCrossed,
  patternColor: "rgba(255,255,255,0.07)",
};

export function getCuisineStyle(cuisine: string): CuisineStyle {
  return CUISINE_STYLES.find((entry) => entry.match.test(cuisine))?.style ?? DEFAULT_STYLE;
}

/**
 * Editorial vector artwork representing a restaurant cuisine or food category.
 * Avoids broken external stock URLs while delivering a cohesive commercial look.
 */
export function CuisineArt({
  cuisine,
  label,
  className = "h-36 w-full",
  compact = false,
}: {
  cuisine: string;
  label?: string;
  className?: string;
  compact?: boolean;
}) {
  const style = getCuisineStyle(cuisine);
  const Icon = style.icon;

  return (
    <div
      className={`relative overflow-hidden bg-gradient-to-br ${style.bg} ${className}`}
      aria-hidden="true"
    >
      {/* Subtle geometric culinary rings */}
      <svg
        className="absolute inset-0 h-full w-full"
        viewBox="0 0 320 160"
        preserveAspectRatio="xMidYMid slice"
      >
        <circle cx="275" cy="25" r="76" fill="none" stroke={style.patternColor} strokeWidth="20" />
        <circle cx="48" cy="145" r="64" fill={style.patternColor} />
        <circle cx="240" cy="128" r="24" fill="none" stroke={style.patternColor} strokeWidth="2" />
      </svg>

      <div className="relative flex h-full w-full items-center justify-between p-4">
        <div className="flex flex-col justify-end self-end">
          {!compact && (
            <span
              className="text-[10px] font-semibold uppercase tracking-[0.14em]"
              style={{ color: style.accent }}
            >
              {label ?? cuisine}
            </span>
          )}
        </div>
        <div
          className={`flex items-center justify-center rounded-2xl border border-white/15 bg-white/10 backdrop-blur-[2px] ${
            compact ? "h-10 w-10" : "h-12 w-12"
          }`}
        >
          <span style={{ color: style.accent }}>
            <Icon className={compact ? "h-5 w-5" : "h-6 w-6"} />
          </span>
        </div>
      </div>
    </div>
  );
}
