"use client";

import { Box, Grid3x3, RotateCcw, RotateCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

type ShadingMode = "surface" | "resin-clay" | "fdm-clay";

interface MeshViewerProps {
  /** URL of the GLB file to display, or null before the first render. */
  glbUrl: string | null;
  /** Default shading preset matching the current output mode. */
  defaultShading?: ShadingMode;
  /** Optional caption shown in the bottom-left corner (e.g. dimensions). */
  caption?: string | null;
  className?: string;
}

const CLAY_COLORS: Record<Exclude<ShadingMode, "surface">, number> = {
  "resin-clay": 0xa2acb5,
  "fdm-clay": 0xcbbba2,
};

/** Interactive Three.js GLB viewer with studio lighting, build plate, clay modes & wireframe. */
export function MeshViewer({
  glbUrl,
  defaultShading = "surface",
  caption = null,
  className,
}: MeshViewerProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const resetRef = useRef<(() => void) | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const rootGroupRef = useRef<THREE.Group | null>(null);
  const originalsRef = useRef<Map<THREE.Mesh, THREE.Material | THREE.Material[]>>(new Map());

  const [shadingChoice, setShadingChoice] = useState<{
    base: ShadingMode;
    value: ShadingMode;
  }>({ base: defaultShading, value: defaultShading });
  const shading = shadingChoice.base === defaultShading ? shadingChoice.value : defaultShading;

  const [wireframe, setWireframe] = useState(false);
  const [turntable, setTurntable] = useState(true);
  const [viewerState, setViewerState] = useState<{
    url: string | null;
    status: "idle" | "ready" | "error" | "no-webgl";
  }>({ url: null, status: "idle" });

  const meshReady = Boolean(glbUrl && viewerState.url === glbUrl && viewerState.status === "ready");
  const loading = Boolean(glbUrl && viewerState.url !== glbUrl);
  const webglUnavailable = Boolean(
    glbUrl && viewerState.url === glbUrl && viewerState.status === "no-webgl",
  );
  const loadError =
    glbUrl && viewerState.url === glbUrl && viewerState.status === "error"
      ? "Could not load the 3D mesh preview."
      : null;

  // Apply shading / wireframe overrides without reloading the GLB.
  useEffect(() => {
    const group = rootGroupRef.current;
    if (!group || !meshReady) return;
    const clayMat =
      shading === "surface"
        ? null
        : new THREE.MeshStandardMaterial({
            color: CLAY_COLORS[shading],
            roughness: shading === "resin-clay" ? 0.42 : 0.68,
            metalness: shading === "resin-clay" ? 0.08 : 0.02,
            wireframe,
          });

    group.traverse((obj) => {
      if (!(obj instanceof THREE.Mesh)) return;
      if (clayMat) {
        obj.material = clayMat;
        return;
      }
      const original = originalsRef.current.get(obj);
      if (original) {
        obj.material = original;
        const mats = Array.isArray(original) ? original : [original];
        for (const mat of mats) {
          if ("wireframe" in mat) {
            (mat as THREE.MeshStandardMaterial).wireframe = wireframe;
          }
        }
      }
    });

    return () => {
      clayMat?.dispose();
    };
  }, [shading, wireframe, meshReady]);

  // Keep OrbitControls autoRotate synced with toggle.
  useEffect(() => {
    if (controlsRef.current) {
      controlsRef.current.autoRotate = turntable;
    }
  }, [turntable]);

  // Mount Three.js scene and load GLB whenever `glbUrl` changes.
  useEffect(() => {
    const host = hostRef.current;
    const originals = originalsRef.current;
    if (!host || !glbUrl) {
      return;
    }

    let disposed = false;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
    } catch {
      queueMicrotask(() => {
        if (!disposed) setViewerState({ url: glbUrl, status: "no-webgl" });
      });
      return () => {
        disposed = true;
      };
    }

    const width = Math.max(host.clientWidth, 320);
    const height = Math.max(host.clientHeight, 320);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.1;
    renderer.setClearColor(0x161616, 1);

    host.replaceChildren(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, width / height, 0.01, 100);
    camera.position.set(1.6, 1.15, 2.0);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.07;
    controls.autoRotate = turntable;
    controls.autoRotateSpeed = 1.4;
    controls.target.set(0, 0.5, 0);
    controlsRef.current = controls;

    // Studio 3-point lighting tailored for miniature sculpting inspection.
    const hemi = new THREE.HemisphereLight(0xf5f4ef, 0x26262a, 0.85);
    scene.add(hemi);
    const key = new THREE.DirectionalLight(0xfff7e6, 2.1);
    key.position.set(3, 5, 4);
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xcbd8ef, 0.85);
    fill.position.set(-4, 2.5, 2);
    scene.add(fill);
    const rim = new THREE.DirectionalLight(0xf2d14f, 0.65);
    rim.position.set(0, 3.5, -4.5);
    scene.add(rim);

    // Subtle slicer build-plate grid sitting at Y = 0.
    const grid = new THREE.GridHelper(3.0, 15, 0x4b4b48, 0x2b2b29);
    scene.add(grid);

    const rootGroup = new THREE.Group();
    scene.add(rootGroup);
    rootGroupRef.current = rootGroup;
    originals.clear();

    const frameCamera = () => {
      const box = new THREE.Box3().setFromObject(rootGroup);
      if (box.isEmpty()) return;
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 0.1);
      const dist = maxDim * 1.95;
      camera.position.set(center.x + dist * 0.65, center.y + dist * 0.35, center.z + dist * 0.9);
      controls.target.copy(center);
      controls.update();
    };
    resetRef.current = frameCamera;

    let rafId = 0;
    const animate = () => {
      if (disposed) return;
      rafId = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (!rect || rect.width <= 0 || rect.height <= 0) return;
      camera.aspect = rect.width / rect.height;
      camera.updateProjectionMatrix();
      renderer.setSize(rect.width, rect.height);
    });
    observer.observe(host);

    const loader = new GLTFLoader();
    loader.load(
      glbUrl,
      (gltf) => {
        if (disposed) return;
        const model = gltf.scene;

        // Normalize height & ground onto build plate Y = 0 for consistent inspection.
        const rawBox = new THREE.Box3().setFromObject(model);
        const rawSize = rawBox.getSize(new THREE.Vector3());
        const rawCenter = rawBox.getCenter(new THREE.Vector3());
        const maxExtent = Math.max(rawSize.x, rawSize.y, rawSize.z, 1e-4);
        const normScale = 1.15 / maxExtent;
        model.scale.setScalar(normScale);
        model.position.set(
          -rawCenter.x * normScale,
          -rawBox.min.y * normScale,
          -rawCenter.z * normScale,
        );

        model.traverse((obj) => {
          if (obj instanceof THREE.Mesh) {
            originals.set(obj, obj.material);
          }
        });

        rootGroup.add(model);
        frameCamera();
        setViewerState({ url: glbUrl, status: "ready" });
      },
      undefined,
      () => {
        if (disposed) return;
        setViewerState({ url: glbUrl, status: "error" });
      },
    );

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      observer.disconnect();
      controls.dispose();
      controlsRef.current = null;
      resetRef.current = null;
      rootGroupRef.current = null;
      originals.clear();
      scene.traverse((obj) => {
        if (obj instanceof THREE.Mesh) {
          obj.geometry.dispose();
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          mats.forEach((m) => m.dispose());
        }
      });
      renderer.dispose();
      host.replaceChildren();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [glbUrl]);

  return (
    <div
      className={cn(
        "relative flex min-h-[24rem] flex-col overflow-hidden rounded-md border bg-[#161616] lg:min-h-[30rem]",
        className,
      )}
    >
      {/* Top shading & inspection toolbar */}
      <div className="z-10 flex flex-wrap items-center justify-between gap-2 border-b border-border/80 bg-card/90 px-3 py-2 backdrop-blur-xs">
        <div role="group" aria-label="Viewport shading" className="flex items-center gap-1">
          {(
            [
              ["surface", "Surface"],
              ["resin-clay", "Resin Clay"],
              ["fdm-clay", "FDM Clay"],
            ] as const
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              onClick={() => setShadingChoice({ base: defaultShading, value: mode })}
              className={cn(
                "rounded-sm px-2.5 py-1 text-xs font-medium transition-colors",
                shading === mode
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-secondary hover:text-foreground",
              )}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1">
          <Button
            type="button"
            variant={wireframe ? "secondary" : "ghost"}
            size="sm"
            onClick={() => setWireframe((v) => !v)}
            title="Toggle wireframe"
            className="h-7 px-2 text-xs"
          >
            <Grid3x3 aria-hidden className="size-3.5" />
            Wireframe
          </Button>
          <Button
            type="button"
            variant={turntable ? "secondary" : "ghost"}
            size="sm"
            onClick={() => setTurntable((v) => !v)}
            title="Toggle turntable spin"
            className="h-7 px-2 text-xs"
          >
            <RotateCw aria-hidden className="size-3.5" />
            Spin
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => resetRef.current?.()}
            title="Reset camera"
            className="h-7 px-2 text-xs"
          >
            <RotateCcw aria-hidden className="size-3.5" />
            Reset
          </Button>
        </div>
      </div>

      {/* Three.js canvas host */}
      <div className="relative flex-1">
        <div
          ref={hostRef}
          role="region"
          aria-label="Interactive 3D model viewer"
          className="h-full min-h-[22rem] w-full cursor-grab active:cursor-grabbing lg:min-h-[28rem]"
        />

        {!glbUrl && (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center">
            <Box aria-hidden className="size-10 text-muted-foreground/60" />
            <div className="max-w-sm space-y-1">
              <p className="font-medium text-foreground">No 3D mesh yet</p>
              <p className="text-sm text-muted-foreground">
                Upload 1 to 4 reference photos on the left, review the Colab cost estimate, and
                generate your 3D model.
              </p>
            </div>
          </div>
        )}

        {webglUnavailable && glbUrl && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-card/95 p-6 text-center">
            <Box aria-hidden className="size-8 text-primary" />
            <p className="font-medium">3D mesh is ready</p>
            <p className="max-w-sm text-sm text-muted-foreground">
              Interactive WebGL preview is unavailable in this browser session, but your GLB, STL
              and 3MF files are ready to download below.
            </p>
          </div>
        )}

        {loading && !webglUnavailable && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-background/50">
            <p className="rounded-sm bg-card px-3 py-1.5 text-sm text-muted-foreground">
              Loading 3D mesh…
            </p>
          </div>
        )}

        {loadError && (
          <div className="absolute inset-0 flex items-center justify-center bg-background/80 p-4">
            <p className="text-sm text-destructive">{loadError}</p>
          </div>
        )}

        {caption && glbUrl && !loading && (
          <p className="pointer-events-none absolute bottom-3 left-3 rounded-sm bg-background/80 px-2.5 py-1 text-xs text-muted-foreground backdrop-blur-xs">
            {caption} · Drag to orbit · Scroll to zoom
          </p>
        )}
      </div>
    </div>
  );
}
