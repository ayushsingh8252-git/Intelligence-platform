"use client";

import * as React from "react";
import "leaflet/dist/leaflet.css";
import { MapContainer, TileLayer, CircleMarker, Tooltip } from "react-leaflet";

export interface MapPoint {
  id: string;
  lat: number;
  lng: number;
  label: string;
  detail?: string;
  primary?: boolean;
}

/** OpenStreetMap tiles; markers are real geocoded points only — nothing is placed without coordinates. */
export default function PointsMap({ points, height = 360 }: { points: MapPoint[]; height?: number }) {
  if (!points.length) return null;
  const center: [number, number] = [points[0].lat, points[0].lng];
  const bounds = points.length > 1 ? (points.map((p) => [p.lat, p.lng]) as [number, number][]) : undefined;
  return (
    <div style={{ height }} className="overflow-hidden rounded-lg border border-border">
      <MapContainer
        center={center}
        zoom={12}
        bounds={bounds}
        boundsOptions={{ padding: [40, 40] }}
        scrollWheelZoom={false}
        style={{ height: "100%", width: "100%" }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {points.map((p) => (
          <CircleMarker
            key={p.id}
            center={[p.lat, p.lng]}
            radius={p.primary ? 10 : 7}
            pathOptions={{
              color: "#ffffff",
              weight: 2,
              fillColor: p.primary ? "#0f766e" : "#257de0",
              fillOpacity: 0.95,
            }}
          >
            <Tooltip direction="top" offset={[0, -6]}>
              <div style={{ fontWeight: 600 }}>{p.label}</div>
              {p.detail && <div style={{ fontSize: 11 }}>{p.detail}</div>}
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}
