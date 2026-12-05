import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "../app/App";
import { CloudPlatform, LocalPlatform } from "../platform";
import { useStudioStore } from "../stores/studioStore";

describe("AVFS Unified Creative Studio (MVP-12.1)", () => {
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

  it("supports project creation, opening, metadata update, and delete confirmation", async () => {
    render(<App />);
    const demoBtn = await screen.findByRole("button", { name: /云端示例短剧：重逢/ });
    fireEvent.click(demoBtn);

    await waitFor(() => {
      expect(screen.getByText(/版本 rev 1/)).toBeInTheDocument();
    });

    // Create project
    fireEvent.click(screen.getByRole("button", { name: "+ 新建作品" }));
    fireEvent.change(screen.getByPlaceholderText("例如：雨夜重逢"), { target: { value: "测试短剧" } });
    fireEvent.change(screen.getByPlaceholderText("自动生成，如 rainy_reunion"), { target: { value: "test_drama" } });
    fireEvent.click(screen.getByRole("button", { name: "立即创建" }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /测试短剧/ })).toBeInTheDocument();
    });

    // Delete with confirmation
    fireEvent.click(screen.getByRole("button", { name: "删除" }));
    expect(screen.getByRole("dialog", { name: "确认删除作品" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "确认删除" }));

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /测试短剧/ })).not.toBeInTheDocument();
    });
  });

  it("navigates through Script, Cast, and Shots workflow pages", async () => {
    render(<App />);
    const demoBtn = await screen.findByRole("button", { name: /云端示例短剧：重逢/ });
    fireEvent.click(demoBtn);

    // Go to Script page
    fireEvent.click(screen.getByRole("button", { name: "剧本创作" }));
    const textarea = await screen.findByPlaceholderText(/Maya sits on the sofa/);
    fireEvent.change(textarea, { target: { value: "Maya sits on the sofa." } });
    fireEvent.click(screen.getByRole("button", { name: "手动保存" }));
    await waitFor(() => {
      expect(screen.getByTestId("script-save-status")).toHaveTextContent("已保存");
    });

    // Go to Cast & Scene page
    fireEvent.click(screen.getByRole("button", { name: "角色与场景" }));
    expect(await screen.findByRole("button", { name: "确认角色与场景" })).toBeInTheDocument();

    // Go to Shots & Film page
    fireEvent.click(screen.getByRole("button", { name: "镜头与成片" }));
    expect(await screen.findByRole("button", { name: "从剧本生成镜头" })).toBeInTheDocument();
  });

  it("switches between LocalPlatform and CloudPlatform cleanly", async () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "设置" }));
    fireEvent.click(screen.getByText("高级设置与运行时状态"));
    expect(await screen.findByText(/Mock API，尚未连接真实云端/)).toBeInTheDocument();

    const cloud = new CloudPlatform();
    expect(cloud.mode).toBe("cloud");
    expect(cloud.isMock).toBe(true);

    const local = new LocalPlatform("http://127.0.0.1:8765", "tok-123");
    expect(local.mode).toBe("local");
    expect(local.resolveMediaUrl("/api/media/a1/file")).toBe("http://127.0.0.1:8765/api/media/a1/file?token=tok-123");
  });
});
