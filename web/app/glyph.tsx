import icons from "./icons";

export function Icon({name, size = 20}: {name: keyof typeof icons; size?: number}) {
  return <svg width={size} height={size} aria-hidden="true" viewBox="0 0 24 24"
    stroke="currentColor" strokeWidth={1.85} strokeLinecap="round" strokeLinejoin="round"
    fill={name === "play" ? "currentColor" : "none"}><path d={icons[name]}/></svg>;
}
