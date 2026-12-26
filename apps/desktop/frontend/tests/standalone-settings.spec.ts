import { expect, test } from "@playwright/test";
import { registerTests } from "../../../../packages/ui/tests/e2e/standalone-settings";
import { expectCardSurface } from "../../../../packages/ui/tests/e2e/color-helper";
import { fakeApi } from "../../../../packages/ui/sandbox/fixtures";
import { registerDesktopSetup } from "./shared-setup";

registerDesktopSetup();
registerTests({
  manualKeys: true,
  categories: {
    en: [
      "General", "Models & connections", "Stage models", "Workflow",
      "Advanced", "Diagnostics and feedback",
    ],
    "zh-CN": [
      "通用", "模型与接口", "各阶段模型", "翻译流程",
      "高级", "诊断与反馈",
    ],
  },
});
