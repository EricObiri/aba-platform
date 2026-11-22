import { useEffect } from "react";
import L from "leaflet";
import { MapContainer, Marker, Polyline, TileLayer, useMap, useMapEvents } from "react-leaflet";

const TILE_URL = import.meta.env.VITE_TILE_URL || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTR = import.meta.env.VITE_TILE_ATTRIBUTION || "&copy; OpenStreetMap contributors";
export const ACCRA: [number, number] = [5.59, -0.2];

const pickupIcon = L.divIcon({
  className: "",
  html: '<div class="pin pin-pickup"><span></span></div>',
  iconSize: [30, 40], iconAnchor: [15, 38],
});
const dropoffIcon = L.divIcon({
  className: "",
  html: '<div class="pin pin-dropoff"><span></span></div>',
  iconSize: [30, 40], iconAnchor: [15, 38],
});
const vanIcon = L.divIcon({
  className: "",
  html: `<div class="van-marker"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h11l4 4h3v5h-2"/><path d="M3 7v9h2"/><circle cx="7.5" cy="16.5" r="1.8"/><circle cx="16.5" cy="16.5" r="1.8"/><path d="M9.5 16.5h5"/></svg></div>`,
  iconSize: [38, 38], iconAnchor: [19, 19],
});

type LatLng = [number, number];

function Fit({ points, padBottom }: { points: LatLng[]; padBottom: number }) {
  const map = useMap();
  const key = points.map((p) => p.map((n) => n.toFixed(3)).join(",")).join("|");
  useEffect(() => {
    if (!points.length) return;
    if (points.length === 1) map.setView(points[0], 15, { animate: true });
    else map.fitBounds(L.latLngBounds(points), { paddingTopLeft: [40, 70], paddingBottomRight: [40, padBottom], animate: true, maxZoom: 16 });
    // Re-fit only when the set of points meaningfully changes, not on every vehicle nudge.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, padBottom]);
  return null;
}

function Taps({ onTap }: { onTap?: (p: LatLng) => void }) {
  useMapEvents({ click: (e) => onTap?.([e.latlng.lat, e.latlng.lng]) });
  return null;
}

export default function RideMap({ pickup, dropoff, vehicle, follow, padBottom = 320, onTap, pulse }: {
  pickup?: LatLng | null; dropoff?: LatLng | null; vehicle?: LatLng | null;
  /** Points to keep in view. Defaults to everything shown. */
  follow?: LatLng[]; padBottom?: number; onTap?: (p: LatLng) => void; pulse?: boolean;
}) {
  const shown = [pickup, dropoff, vehicle].filter(Boolean) as LatLng[];
  return (
    <MapContainer center={pickup ?? ACCRA} zoom={13} zoomControl={false} attributionControl
      style={{ position: "absolute", inset: 0 }}>
      <TileLayer url={TILE_URL} attribution={TILE_ATTR} />
      <Fit points={follow ?? shown} padBottom={padBottom} />
      <Taps onTap={onTap} />
      {pickup && dropoff && (
        <Polyline positions={[pickup, dropoff]} pathOptions={{ color: "#14415e", weight: 4, dashArray: "2 9", lineCap: "round" }} />
      )}
      {vehicle && pickup && (
        <Polyline positions={[vehicle, pickup]} pathOptions={{ color: "#6bb8e6", weight: 5, opacity: 0.9, lineCap: "round" }} />
      )}
      {pickup && <Marker position={pickup} icon={pulse ? L.divIcon({ className: "", html: '<div class="pin pin-pickup searching"><span></span></div>', iconSize: [30, 40], iconAnchor: [15, 38] }) : pickupIcon} />}
      {dropoff && <Marker position={dropoff} icon={dropoffIcon} />}
      {vehicle && <Marker position={vehicle} icon={vanIcon} zIndexOffset={1000} />}
    </MapContainer>
  );
}
