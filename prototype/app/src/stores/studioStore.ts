import { create } from "zustand";
import { createPlatformAdapter, type PlatformAdapter } from "../platform";
import type { NavTab, RuntimeEnvironment } from "../types/avfs";

interface StudioState {
  mode: RuntimeEnvironment;
  adapter: PlatformAdapter;
  activeTab: NavTab;
  selectedProjectId: string | null;
  activeJobId: string | null;
  setMode: (mode: RuntimeEnvironment) => Promise<void>;
  setActiveTab: (tab: NavTab) => void;
  setSelectedProjectId: (projectId: string | null) => void;
  setActiveJobId: (jobId: string | null) => void;
}

const initialAdapter = createPlatformAdapter("local");

export const useStudioStore = create<StudioState>((set) => ({
  mode: "local",
  adapter: initialAdapter,
  activeTab: "works",
  selectedProjectId: null,
  activeJobId: null,
  setMode: async (mode) => {
    const adapter = createPlatformAdapter(mode);
    await adapter.init();
    set({ mode, adapter, selectedProjectId: null, activeJobId: null });
  },
  setActiveTab: (activeTab) => set({ activeTab }),
  setSelectedProjectId: (selectedProjectId) => set({ selectedProjectId }),
  setActiveJobId: (activeJobId) => set({ activeJobId }),
}));
