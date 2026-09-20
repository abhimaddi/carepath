"use client";
import { useEffect, useRef, useState } from "react";
import { regionContains } from "@/lib/body-regions";
import { regionLabels, type Region } from "@/lib/discharge";
// Original CarePath SVG, a broad spatial orientation aid, not an anatomical mesh.
const regions: Record<
  Region,
  { x: number; y: number; rx: number; ry: number }
> = {
  head: { x: 100, y: 38, rx: 25, ry: 28 },
  chest: { x: 100, y: 103, rx: 32, ry: 24 },
  abdomen: { x: 100, y: 148, rx: 28, ry: 23 },
  pelvis: { x: 100, y: 184, rx: 29, ry: 19 },
  left_arm: { x: 151, y: 139, rx: 16, ry: 53 },
  right_arm: { x: 49, y: 139, rx: 16, ry: 53 },
  left_leg: { x: 120, y: 263, rx: 17, ry: 65 },
  right_leg: { x: 80, y: 263, rx: 17, ry: 65 },
  general: { x: 100, y: 169, rx: 77, ry: 158 },
};
export function BodyRegionFallback({ region }: { region: Region }) {
  const location = regions[region];
  if (!location)
    return (
      <p>
        Body illustration unavailable. Your written instructions remain
        available below.
      </p>
    );
  return (
    <figure style={{ margin: "16px auto", textAlign: "center" }}>
      <svg
        viewBox="0 0 200 340"
        role="img"
        aria-label={`${regionLabels[region]} highlighted on a front-view body outline`}
        style={{ height: 260, maxWidth: "100%" }}
      >
        <path
          d="M100 12 C70 12 67 56 86 66 L86 76 C64 79 48 91 43 115 L27 184 Q25 197 37 199 Q47 200 51 187 L67 131 L65 184 Q62 209 67 231 L65 311 Q64 325 78 326 Q89 327 90 313 L100 226 L110 313 Q111 327 123 326 Q136 325 135 311 L133 231 Q138 209 135 184 L133 131 L149 187 Q153 200 163 199 Q175 197 173 184 L157 115 Q152 88 114 76 L114 66 C133 56 130 12 100 12 Z"
          fill="#e6efec"
          stroke="#567b70"
          strokeWidth="2"
        />
        <ellipse
          cx={location.x}
          cy={location.y}
          rx={location.rx}
          ry={location.ry}
          fill="#d8a25b"
          fillOpacity=".5"
          stroke="#97651f"
          strokeWidth="2"
        />
      </svg>
      <figcaption>
        {regionLabels[region]} · General location, not a diagnosis
      </figcaption>
    </figure>
  );
}

export default function BodyRegion({ region }: { region: Region }) {
  const host = useRef<HTMLDivElement>(null);
  const reset = useRef<() => void>(() => {});
  const rotate = useRef<(angle: number) => void>(() => {});
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    const cleanup: (() => void)[] = [];
    const timer = setTimeout(() => controller.abort(), 12000);
    setState("loading");
    async function mount() {
      try {
        const [THREE, { OrbitControls }, response] = await Promise.all([
          import("three"),
          import("three/addons/controls/OrbitControls.js"),
          fetch("/anatomy/body-surface.bin", { signal: controller.signal }),
        ]);
        if (!response.ok) throw Error("Unavailable model");
        const buffer = await response.arrayBuffer();
        if (disposed || !host.current) return;
        if (buffer.byteLength !== 811752) throw Error("Incomplete geometry");
        const positions = new Float32Array(buffer, 0, 22902 * 3);
        const indices = new Uint32Array(buffer, 22902 * 12, 134232);
        const geometry = new THREE.BufferGeometry();
        cleanup.push(() => geometry.dispose());
        geometry.setAttribute(
          "position",
          new THREE.BufferAttribute(positions, 3),
        );
        geometry.setIndex(new THREE.BufferAttribute(indices, 1));
        geometry.computeVertexNormals();
        const colors = new Float32Array(positions.length);
        const base = new THREE.Color("#aecbc0"),
          highlight = new THREE.Color("#d79b43");
        for (let i = 0; i < positions.length; i += 3) {
          const color = regionContains(region, positions[i], positions[i + 1])
            ? highlight
            : base;
          color.toArray(colors, i);
        }
        geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
        const material = new THREE.MeshPhongMaterial({
          vertexColors: true,
          shininess: 12,
        });
        cleanup.push(() => material.dispose());
        const renderer = new THREE.WebGLRenderer({
          antialias: true,
          alpha: false,
        });
        cleanup.push(() => {
          renderer.dispose();
          renderer.domElement.remove();
        });
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
        renderer.setClearColor("#f7faf8");
        renderer.domElement.setAttribute("role", "img");
        renderer.domElement.setAttribute(
          "aria-label",
          `${regionLabels[region]} highlighted on an interactive 3D reference body`,
        );
        host.current.appendChild(renderer.domElement);
        const scene = new THREE.Scene();
        scene.add(new THREE.Mesh(geometry, material));
        scene.add(new THREE.HemisphereLight("#ffffff", "#52675d", 2));
        const light = new THREE.DirectionalLight("#ffffff", 2);
        light.position.set(1, 2, 3);
        scene.add(light);
        const camera = new THREE.PerspectiveCamera(36, 1, 0.01, 10);
        camera.position.set(0, 0.88, 3.05);
        const controls = new OrbitControls(camera, renderer.domElement);
        cleanup.push(() => controls.dispose());
        controls.target.set(0, 0.86, 0);
        controls.enablePan = false;
        controls.enableZoom = false;
        controls.minPolarAngle = Math.PI * 0.3;
        controls.maxPolarAngle = Math.PI * 0.7;
        controls.update();
        controls.saveState();
        const render = () => {
          if (!disposed) renderer.render(scene, camera);
        };
        const resize = () => {
          if (!host.current) return;
          const width = host.current.clientWidth;
          renderer.setSize(width, 310);
          camera.aspect = width / 310;
          camera.updateProjectionMatrix();
          render();
        };
        const observer = new ResizeObserver(resize);
        observer.observe(host.current);
        cleanup.push(() => observer.disconnect());
        controls.addEventListener("change", render);
        reset.current = () => {
          controls.reset();
          render();
        };
        rotate.current = (angle) => {
          controls.rotateLeft(angle);
          controls.update();
          render();
        };
        const lost = (event: Event) => {
          event.preventDefault();
          if (!disposed) setState("failed");
        };
        renderer.domElement.addEventListener("webglcontextlost", lost);
        cleanup.push(() =>
          renderer.domElement.removeEventListener("webglcontextlost", lost),
        );
        resize();
        clearTimeout(timer);
        setState("ready");
      } catch {
        if (!disposed) {
          cleanup
            .splice(0)
            .reverse()
            .forEach((fn) => fn());
          setState("failed");
        }
      } finally {
        clearTimeout(timer);
      }
    }
    void mount();
    return () => {
      disposed = true;
      controller.abort();
      clearTimeout(timer);
      cleanup.reverse().forEach((fn) => fn());
    };
  }, [region]);
  return (
    <div>
      {state === "loading" && <p role="status">Loading body view…</p>}
      <div
        ref={host}
        style={{
          height: state === "failed" ? 0 : 310,
          overflow: "hidden",
          maxWidth: "100%",
          borderRadius: 12,
        }}
      />
      {state === "failed" ? (
        <>
          <p className="status-note">
            3D is unavailable. A simple region illustration is shown instead.
          </p>
          <BodyRegionFallback region={region} />
        </>
      ) : (
        <>
          <p className="status-note">
            Drag to explore · Broad location, not a diagnosis
          </p>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              className="action"
              disabled={state !== "ready"}
              onClick={() => rotate.current(0.35)}
              aria-label="Rotate body left"
            >
              ← Rotate
            </button>
            <button
              className="action"
              disabled={state !== "ready"}
              onClick={() => reset.current()}
            >
              Reset view
            </button>
            <button
              className="action"
              disabled={state !== "ready"}
              onClick={() => rotate.current(-0.35)}
              aria-label="Rotate body right"
            >
              Rotate →
            </button>
          </div>
        </>
      )}
      <details className="status-note">
        <summary>About the body illustration</summary>
        <p>
          Adult male reference anatomy, not your scan. BodyParts3D, © The
          Database Center for Life Science licensed under{" "}
          <a href="https://creativecommons.org/licenses/by/4.0/">
            CC Attribution 4.0 International
          </a>
          . Skin surface adapted from{" "}
          <a href="https://github.com/ashemag/human-atlas">Human Atlas</a>;
          regional coloring by CarePath.{" "}
          <a href="/anatomy/ATTRIBUTION.txt">Full attribution</a>.
        </p>
      </details>
    </div>
  );
}
