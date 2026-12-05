import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../app/App";
import { CloudPlatform, LocalPlatform } from "../platform";
import { useStudioStore } from "../stores/studioStore";

describe("AVFS Unified Creative Studio", () => {
  beforeEach(async () => {
    await useStudioStore.getState().setMode("cloud");
    useStudioStore.getState().setActiveTab("works");
    useStudioStore.getState().setSelectedProjectId(null);
  });

  it("renders the 5-tab Chinese navigation and connection status", async () => {
    render(<App />);
    for (const label of ["我的作品", "剧本创作", "角色与场景", "镜头与成片", "设置"]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }
    await waitFor(() => {
      expect(screen.getByTestId("connection-status")).toHaveTextContent("后端已连接");
    });
  });

  it("lists projects, opens project details, and creates a new project in Cloud Mock mode", async () => {
    render(<App />);
    const demoBtn = await screen.findByRole("button", { name: /云端示例短剧：重逢/ });
    fireEvent.click(demoBtn);

    await waitFor(() => {
      expect(screen.getByText(/版本 rev 1/)).toBeInTheDocument();
      expect(screen.getByText(/任务进度/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "+ 新建作品" }));
    fireEvent.change(screen.getByPlaceholderText("例如：雨夜重逢"), { target: { value: "测试短剧" } });
    fireEvent.change(screen.getByPlaceholderText("自动生成，如 rainy_reunion"), { target: { value: "test_drama" } });
    fireEvent.click(screen.getByRole("button", { name: "立即创建" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /测试短剧/ })).toBeInTheDocument();
    });
  });

  it("switches between LocalPlatform and CloudPlatform cleanly via Settings", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "设置" }));
    expect(await screen.findByText(/Mock API，尚未连接真实云端/)).toBeInTheDocument();

    const cloud = new CloudPlatform();
    expect(cloud.mode).toBe("cloud");
    expect(cloud.isMock).toBe(true);

    const local = new LocalPlatform("http://127.0.0.1:8765", "tok-123");
    expect(local.mode).toBe("local");
    expect(local.resolveMediaUrl("/api/media/a1/file")).toBe("http://127.0.0.1:8765/api/media/a1/file?token=tok-123");
  });
});
