# Working on the analog front-end design agent

- Start from the requested interfaces, loads, operating corners, mechanical limits and fabrication process. Treat existing boards as regression cases and references. Reuse validated primitives when possible. For a new function outside the current models, extend the maintained Python models, design search and physical rules before generating. Never substitute a similar board or drop an unsupported requirement.
- For each new capability, cover a new feasible brief and a failing boundary. Record part assumptions, electrical and thermal margins, actual layout and manufacturing evidence, and outstanding bench tests separately. Do not infer hardware qualification from a successful export.
- Treat each board type as a maintained topology. Keep electrical calculations in Python and editor calls in the official LCEDA CLI scripts.
- Prefer compact layouts within electrical, assembly and mechanical constraints. Preserve explicit dimensions. When the outline is unspecified, avoid inheriting an example's size. Use the compact ECG examples for redraws and verify both area and package utilization from the editor readback.
- For automatic outlines, declare area, minimum package utilization and maximum continuous free-rectangle limits via `density_limits`. Compare feasible outlines before choosing one. When adding a power block, repack the whole board and constrain unused area inside the power zone. Inspect both the proposed placement and the editor readback in `packing-check.json`. Keep a regression case with excessive local whitespace even when overall utilization passes. Preserve explicit user dimensions and signal clearances.
- A board-generating topology must declare schematic regions, a directly wired main signal chain, PCB signal order, route priorities, and placement bounds for feedback, filtering, bypass parts and connectors. Use `layout.validate_layout` and keep readback and connectivity checks enabled.
- Keep the schematic and PCB in one EPRJ3 per requested design. Temporary native projects must leave the editor's default project directory once the owned session closes. Use new output folders for separate requested revisions and keep existing user projects untouched.
- Verify changed topologies with `python -m unittest -v`. For editor changes, run both ECG regression cases in an internal test folder, inspect the native schematic and PCB previews, check the relocated PCB in the editor, and inspect the exported dimensions, drills and placements. Do not include regression cases in a product delivery.
- Keep power and digital routes away from sensitive inputs where the topology allows. Report layout and export checks separately from measured electrical behavior. This ECG design is for simulator bench use.

## 默认交付成品设计

- 用户说“画板”“做板”时，默认目标是可继续制板、装配、烧录及验收的完整设计。按用户的成品接口、机电约束、负载和使用方式设计。将内部回归样例、调试项目和失败导出留在独立工作目录，交付入口只链接用户所需的完整版本。
- 设计时检查主供电、稳压和保护、启动和下载、通信、状态指示、线束防误插、维修调试和安装空间。优先采用有明确配对料号的集中接口。FPGA 项目提供管脚约束、可综合逻辑、成像或处理链验证和上板检查表。用户要求的功能必须标明实装、逻辑实现、外接依赖和未验证状态。
- 成品设计包含原生原理图与 PCB、物料和装配表、接线表、制造检查、固件及测试证据。保留所有回归和回读门槛。仅模型计算、失败的导出、尚待装配的硬件和未实测的性能均须明确标识，不得宣称实物已交付或量产放行。
