"use client";

import "leaflet/dist/leaflet.css";
import React, { useEffect, useRef } from "react";
import { Compass, Layers, MapPin, Navigation } from "lucide-react";
import { MaskedMemorySummary, PlaceStream } from "@/lib/types";

interface Props {
  activePlace: PlaceStream | null;
  unlockedMemories: MaskedMemorySummary[];
  onSelectMemoryPin?: (mem: MaskedMemorySummary) => void;
}

const SG_CENTER: [number, number] = [1.31, 103.855];

export default function SpatialMapStage({
  activePlace,
  unlockedMemories,
  onSelectMemoryPin,
}: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<import("leaflet").Map | null>(null);
  const markersLayerRef = useRef<import("leaflet").LayerGroup | null>(null);
  const leafletModRef = useRef<typeof import("leaflet") | null>(null);

  // Initialize Leaflet street-level dark-obsidian Singapore map (zero API key required)
  useEffect(() => {
    let cancelled = false;

    async function initMap() {
      if (!containerRef.current || mapRef.current) return;
      const L = await import("leaflet");
      if (cancelled || !containerRef.current) return;
      leafletModRef.current = L;

      const map = L.map(containerRef.current, {
        center: SG_CENTER,
        zoom: 12,
        zoomControl: false,
        attributionControl: false,
      });

      L.tileLayer(
        "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        {
          maxZoom: 19,
          subdomains: "abcd",
        }
      ).addTo(map);

      L.control.zoom({ position: "bottomright" }).addTo(map);

      const layerGroup = L.layerGroup().addTo(map);
      mapRef.current = map;
      markersLayerRef.current = layerGroup;

      // Trigger initial pin render after map mounts
      renderPins(L, layerGroup);
    }

    const renderPins = (
      L: typeof import("leaflet"),
      group: import("leaflet").LayerGroup
    ) => {
      group.clearLayers();
      for (const mem of unlockedMemories) {
        if (!mem.place) continue;
        const isSelected =
          activePlace &&
          Math.abs(activePlace.lat - mem.place.lat) < 0.0008 &&
          Math.abs(activePlace.lng - mem.place.lng) < 0.0008;

        const icon = L.divIcon({
          className: "memories-map-pin",
          html: `
            <div style="position:relative;display:flex;align-items:center;justify-content:center;">
              ${
                isSelected
                  ? `<span style="position:absolute;width:36px;height:36px;border-radius:9999px;background:rgba(229,169,60,0.28);border:1.5px solid #E5A93C;animation:ping 1.6s cubic-bezier(0,0,0.2,1) infinite;"></span>`
                  : ""
              }
              <span style="width:${isSelected ? 16 : 12}px;height:${
            isSelected ? 16 : 12
          }px;border-radius:9999px;background:${
            isSelected ? "#F3CB78" : "#E5A93C"
          };border:2px solid #0F1115;box-shadow:0 0 14px rgba(229,169,60,0.85);"></span>
            </div>
          `,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });

        const marker = L.marker([mem.place.lat, mem.place.lng], { icon })
          .bindTooltip(
            `<div style="font-family:Inter,sans-serif;font-size:11px;font-weight:600;color:#FAF6EE;">${mem.place.name}</div>`,
            {
              direction: "top",
              offset: [0, -10],
              className: "memories-dark-tooltip",
            }
          )
          .addTo(group);

        marker.on("click", () => onSelectMemoryPin?.(mem));
      }

      // Highlight soft-unlocked active place even if not in static unlockedMemories
      if (
        activePlace &&
        !unlockedMemories.some(
          (m) =>
            m.place &&
            Math.abs(m.place.lat - activePlace.lat) < 0.0008 &&
            Math.abs(m.place.lng - activePlace.lng) < 0.0008
        )
      ) {
        const icon = L.divIcon({
          className: "memories-map-pin",
          html: `
            <div style="position:relative;display:flex;align-items:center;justify-content:center;">
              <span style="position:absolute;width:36px;height:36px;border-radius:9999px;background:rgba(52,211,153,0.28);border:1.5px solid #34D399;animation:ping 1.6s cubic-bezier(0,0,0.2,1) infinite;"></span>
              <span style="width:16px;height:16px;border-radius:9999px;background:#34D399;border:2px solid #0F1115;box-shadow:0 0 14px rgba(52,211,153,0.9);"></span>
            </div>
          `,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });

        L.marker([activePlace.lat, activePlace.lng], { icon })
          .bindTooltip(
            `<div style="font-family:Inter,sans-serif;font-size:11px;font-weight:600;color:#ECFDF5;">${activePlace.name}</div>`,
            {
              direction: "top",
              offset: [0, -10],
              className: "memories-dark-tooltip",
            }
          )
          .addTo(group);
      }
    };

    void initMap();

    return () => {
      cancelled = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        markersLayerRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Refresh markers whenever unlockedMemories or activePlace changes
  useEffect(() => {
    const L = leafletModRef.current;
    const group = markersLayerRef.current;
    if (!L || !group) return;

    group.clearLayers();
    for (const mem of unlockedMemories) {
      if (!mem.place) continue;
      const isSelected =
        activePlace &&
        Math.abs(activePlace.lat - mem.place.lat) < 0.0008 &&
        Math.abs(activePlace.lng - mem.place.lng) < 0.0008;

      const icon = L.divIcon({
        className: "memories-map-pin",
        html: `
          <div style="position:relative;display:flex;align-items:center;justify-content:center;">
            ${
              isSelected
                ? `<span style="position:absolute;width:36px;height:36px;border-radius:9999px;background:rgba(229,169,60,0.28);border:1.5px solid #E5A93C;animation:ping 1.6s cubic-bezier(0,0,0.2,1) infinite;"></span>`
                : ""
            }
            <span style="width:${isSelected ? 16 : 12}px;height:${
          isSelected ? 16 : 12
        }px;border-radius:9999px;background:${
          isSelected ? "#F3CB78" : "#E5A93C"
        };border:2px solid #0F1115;box-shadow:0 0 14px rgba(229,169,60,0.85);"></span>
          </div>
        `,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });

      const marker = L.marker([mem.place.lat, mem.place.lng], { icon })
        .bindTooltip(
          `<div style="font-family:Inter,sans-serif;font-size:11px;font-weight:600;color:#FAF6EE;">${mem.place.name}</div>`,
          {
            direction: "top",
            offset: [0, -10],
            className: "memories-dark-tooltip",
          }
        )
        .addTo(group);

      marker.on("click", () => onSelectMemoryPin?.(mem));
    }

    if (
      activePlace &&
      !unlockedMemories.some(
        (m) =>
          m.place &&
          Math.abs(m.place.lat - activePlace.lat) < 0.0008 &&
          Math.abs(m.place.lng - activePlace.lng) < 0.0008
      )
    ) {
      const icon = L.divIcon({
        className: "memories-map-pin",
        html: `
          <div style="position:relative;display:flex;align-items:center;justify-content:center;">
            <span style="position:absolute;width:36px;height:36px;border-radius:9999px;background:rgba(52,211,153,0.28);border:1.5px solid #34D399;animation:ping 1.6s cubic-bezier(0,0,0.2,1) infinite;"></span>
            <span style="width:16px;height:16px;border-radius:9999px;background:#34D399;border:2px solid #0F1115;box-shadow:0 0 14px rgba(52,211,153,0.9);"></span>
          </div>
        `,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });

      L.marker([activePlace.lat, activePlace.lng], { icon })
        .bindTooltip(
          `<div style="font-family:Inter,sans-serif;font-size:11px;font-weight:600;color:#ECFDF5;">${activePlace.name}</div>`,
          {
            direction: "top",
            offset: [0, -10],
            className: "memories-dark-tooltip",
          }
        )
        .addTo(group);
    }
  }, [unlockedMemories, activePlace, onSelectMemoryPin]);

  // Smooth fly-to camera transition upon `ui_sync`
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (activePlace) {
      map.flyTo([activePlace.lat, activePlace.lng], 16, {
        duration: 1.35,
        easeLinearity: 0.25,
      });
    } else {
      map.flyTo(SG_CENTER, 12, { duration: 1.0 });
    }
  }, [activePlace]);

  const displayLat = activePlace?.lat ?? SG_CENTER[0];
  const displayLng = activePlace?.lng ?? SG_CENTER[1];

  return (
    <div className="relative h-full min-h-[420px] w-full overflow-hidden rounded-2xl border border-ambervault-400/20 bg-[#0A0D14] shadow-heirloom">
      {/* Top Spatial Telemetry HUD */}
      <div className="pointer-events-none absolute left-4 right-4 top-4 z-[400] flex flex-wrap items-center justify-between gap-2">
        <div className="pointer-events-auto inline-flex items-center gap-2 rounded-full border border-ambervault-400/30 bg-obsidian-950/85 px-3.5 py-1.5 backdrop-blur-md">
          <Compass className="h-4 w-4 text-ambervault-400" />
          <span className="text-xs font-medium tracking-wide text-[#FAF6EE]">
            {activePlace ? activePlace.name : "Singapore Spatial Stage"}
          </span>
          <span className="rounded bg-ambervault-400/15 px-1.5 py-0.5 font-mono text-[10px] text-ambervault-300">
            {activePlace ? "ZOOM 16x" : "ZOOM 12x"}
          </span>
        </div>

        <div className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-obsidian-950/85 px-3 py-1 font-mono text-[11px] text-zinc-300 backdrop-blur-md">
          <Navigation className="h-3 w-3 text-ambervault-400" />
          {displayLat.toFixed(4)}° N, {displayLng.toFixed(4)}° E
        </div>
      </div>

      {/* Live Street-Level Dark Singapore Map Container */}
      <div ref={containerRef} className="h-full min-h-[420px] w-full z-10" />

      {/* Bottom Spatial Significance Caption */}
      <div className="absolute bottom-4 left-4 right-14 z-[400] flex items-center justify-between gap-3 rounded-xl border border-white/10 bg-obsidian-950/85 px-4 py-2.5 backdrop-blur-md">
        <div className="flex items-center gap-2.5 text-xs">
          <MapPin className="h-4 w-4 shrink-0 text-ambervault-400" />
          <span className="text-zinc-200">
            {activePlace
              ? activePlace.spatial_significance
              : "Click any Singapore memory pin or ask a question below to trigger spatial fly-to."}
          </span>
        </div>
        <span className="hidden shrink-0 items-center gap-1 text-[10px] uppercase tracking-wider text-ambervault-300/80 sm:inline-flex">
          <Layers className="h-3 w-3" />
          Gemini Maps Grounding
        </span>
      </div>
    </div>
  );
}
