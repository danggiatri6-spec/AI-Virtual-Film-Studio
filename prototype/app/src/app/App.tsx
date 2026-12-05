import { useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "../components/Layout";
import { CastAndScenePage } from "../pages/CastAndScenePage";
import { MyWorksPage } from "../pages/MyWorksPage";
import { ScriptPage } from "../pages/ScriptPage";
import { ShotsAndFilmPage } from "../pages/ShotsAndFilmPage";
import { SettingsPage } from "../pages/WorkspacePages";
import { useStudioStore } from "../stores/studioStore";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 3000,
      retry: 1,
    },
  },
});

function StudioContent() {
  const { activeTab, adapter } = useStudioStore();

  useEffect(() => {
    void adapter.init();
  }, [adapter]);

  return (
    <Layout>
      {activeTab === "works" && <MyWorksPage />}
      {activeTab === "script" && <ScriptPage />}
      {activeTab === "cast" && <CastAndScenePage />}
      {activeTab === "shots" && <ShotsAndFilmPage />}
      {activeTab === "settings" && <SettingsPage />}
    </Layout>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <StudioContent />
    </QueryClientProvider>
  );
}
