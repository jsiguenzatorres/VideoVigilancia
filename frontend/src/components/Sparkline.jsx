/** Sparkline SVG a mano (sin librería de gráficos). `points` va de más antiguo
 * a más reciente (izquierda a derecha); `threshold` dibuja una línea
 * punteada opcional (umbral de alerta), atenuable con `thresholdOpacity`. */
export default function Sparkline({ points, threshold, thresholdOpacity = 1 }) {
  if (points.length === 0) return null;
  const width = 280;
  const height = 60;
  const max = Math.max(threshold || 0, ...points, 1);
  const step = points.length > 1 ? width / (points.length - 1) : 0;

  const path = points
    .map((v, i) => `${i === 0 ? "M" : "L"} ${i * step} ${height - (v / max) * height}`)
    .join(" ");

  const thresholdY = threshold ? height - (threshold / max) * height : null;

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-16 w-full">
      {thresholdY !== null && (
        <line
          x1={0}
          y1={thresholdY}
          x2={width}
          y2={thresholdY}
          stroke="#f97316"
          strokeDasharray="4 3"
          strokeWidth={1}
          opacity={thresholdOpacity}
        />
      )}
      <path d={path} fill="none" stroke="#38bdf8" strokeWidth={2} />
    </svg>
  );
}
