import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Facility, MobilityOption, Region, Staff, Summary } from "./types";

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api.get<Staff>("/me"), retry: false });
export const useRegions = () => useQuery({ queryKey: ["regions"], queryFn: () => api.get<Region[]>("/regions"), staleTime: 300_000 });
export const useFacilities = () => useQuery({ queryKey: ["facilities"], queryFn: () => api.get<Facility[]>("/facilities"), staleTime: 300_000 });
export const useOptions = () => useQuery({ queryKey: ["options"], queryFn: () => api.get<MobilityOption[]>("/mobility-options"), staleTime: 300_000 });
export const useSummary = () => useQuery({ queryKey: ["summary"], queryFn: () => api.get<Summary>("/dashboard/summary"), refetchInterval: 15_000 });

export function useOptionNames() {
  const { data } = useOptions();
  const map = new Map((data ?? []).map((o) => [o.code, o.name]));
  return (code: string) => map.get(code) ?? code;
}

const CAN = {
  book: ["booking_agent", "dispatcher", "regional_admin", "super_admin"],
  dispatch: ["dispatcher", "regional_admin", "super_admin"],
  manageDrivers: ["regional_admin", "super_admin"],
  price: ["regional_admin", "super_admin"],
  settings: ["super_admin"],
} as const;

export function useCan() {
  const { data: me } = useMe();
  return (what: keyof typeof CAN) => !!me && (CAN[what] as readonly string[]).includes(me.role);
}
