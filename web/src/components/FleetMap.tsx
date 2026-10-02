import L from "leaflet";
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, Tooltip } from "react-leaflet";
import { relative, time } from "../format";
import type { Ride, VehiclePosition } from "../types";

const TILE_URL = import.meta.env.VITE_TILE_URL || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTR = import.meta.env.VITE_TILE_ATTRIBUTION || "&copy; OpenStreetMap contributors";

export const STATE_COLOR: Record<VehiclePosition["state"], string> = {
  idle: "#1a8a52", to_pickup: "#1f63b5", with_rider: "#d68a0b", offline: "#8a9690",
};
export const STATE_LABEL: Record<VehiclePosition["state"], string> = {
  idle: "Idle", to_pickup: "To pickup", with_rider: "With rider", offline: "Off shift",
};

const pickupIcon = (selected: boolean) => L.divIcon({
  className: "",
  html: `<div style="width:14px;height:14px;transform:rotate(45deg);border:2px solid ${selected ? "#0d6a50" : "#5a6862"};background:${selected ? "#e1efe8" : "#fff"}"></div>`,
  iconSize: [14, 14], iconAnchor: [7, 7],
});

export default function FleetMap({ vehicles, pickups, selected, onSelectRide }: {
  vehicles: VehiclePosition[]; pickups: Ride[]; selected: Ride | null; onSelectRide: (r: Ride) => void;
}) {
  return (
    <MapContainer center={[5.59, -0.2]} zoom={12} scrollWheelZoom style={{ height: "100%" }}>
      <TileLayer url={TILE_URL} attribution={TILE_ATTR} />
      {pickups.map((r) => (
        <Marker key={r.id} position={[r.pickup_lat, r.pickup_lng]} icon={pickupIcon(selected?.id === r.id)}
          eventHandlers={{ click: () => onSelectRide(r) }}>
          <Tooltip direction="top" offset={[0, -6]}>{time(r.pickup_at)} · {r.rider.full_name}</Tooltip>
        </Marker>
      ))}
      {selected && (
        <Polyline positions={[[selected.pickup_lat, selected.pickup_lng], [selected.dropoff_lat, selected.dropoff_lng]]}
          pathOptions={{ color: "#0d6a50", dashArray: "6 6", weight: 2 }} />
      )}
      {vehicles.map((v) => (
        <CircleMarker key={v.vehicle_id} center={[v.lat, v.lng]} radius={8}
          pathOptions={{ color: "#fff", weight: 2, fillColor: STATE_COLOR[v.state], fillOpacity: v.stale ? 0.45 : 1 }}>
          <Popup>
            <strong>{v.driver_name ?? "No driver"}</strong> · {v.plate}<br />
            {v.make_model}{v.capabilities.length ? ` (${v.capabilities.join(", ")})` : ""}<br />
            {STATE_LABEL[v.state]}{v.ride_ref ? ` · ${v.ride_ref}, ${v.rider_name}` : ""}<br />
            <span style={{ color: v.stale ? "#b3261e" : "#5a6862" }}>Last fix {relative(v.recorded_at)} via {v.source}</span>
          </Popup>
        </CircleMarker>
      ))}
    </MapContainer>
  );
}
