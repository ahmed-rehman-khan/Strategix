import { useEffect } from "react";
import { useSettings } from "../settings";

const TARGETS = ".page .card, .page .section, .page .kpis > *";

/** Cards below the fold rise into place as they scroll into view. Anything already on screen is left alone, so
 *  nothing flashes on arrival. Cards that load later (after a request) are picked up too. Off with reduced motion,
 *  and a timer shows everything if the browser never reports an intersection. */
export function ScrollReveal({ route }: { route: string }) {
  const { s } = useSettings();
  useEffect(() => {
    if (s.motion === "reduced" || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }, { rootMargin: "0px 0px -6% 0px", threshold: 0.05 });
    const seen = new WeakSet<Element>();
    const scan = () => {
      document.querySelectorAll<HTMLElement>(TARGETS).forEach((el) => {
        if (seen.has(el) || el.closest(".story, .scrim")) return;
        seen.add(el);
        if (el.getBoundingClientRect().top < window.innerHeight * 0.94) return;
        el.classList.add("rv");
        io.observe(el);
      });
    };
    scan();
    let t = 0;
    const mo = new MutationObserver(() => { window.clearTimeout(t); t = window.setTimeout(scan, 60); });
    const page = document.querySelector(".page");
    if (page) mo.observe(page, { childList: true, subtree: true });
    return () => {
      io.disconnect(); mo.disconnect(); window.clearTimeout(t);
      document.querySelectorAll(".rv").forEach((el) => el.classList.remove("rv", "in"));
    };
  }, [route, s.motion]);
  return null;
}
