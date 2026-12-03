import { useQuery } from "@tanstack/react-query";
import { healthService } from "../services/healthService";

export function useHealthQuery() {
  return useQuery({
    queryKey: ["system", "health"],
    queryFn: healthService.getLiveness,
    retry: 1,
  });
}
