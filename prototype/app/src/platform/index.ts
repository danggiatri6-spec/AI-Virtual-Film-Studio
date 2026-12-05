import type { RuntimeEnvironment } from "../types/avfs";
import { CloudPlatform } from "./cloudPlatform";
import { LocalPlatform } from "./localPlatform";
import type { PlatformAdapter } from "./types";

export type { PlatformAdapter } from "./types";
export { LocalPlatform } from "./localPlatform";
export { CloudPlatform } from "./cloudPlatform";

export function createPlatformAdapter(mode: RuntimeEnvironment, cloudBaseUrl?: string): PlatformAdapter {
  if (mode === "cloud") {
    return new CloudPlatform(cloudBaseUrl);
  }
  return new LocalPlatform();
}
