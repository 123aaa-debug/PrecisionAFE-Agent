# Working on the analog front-end design agent

- Treat each board type as a maintained topology. Keep electrical calculations in Python and editor calls in the official LCEDA CLI scripts.
- A board-generating topology must declare schematic regions, a directly wired main signal chain, PCB signal order, route priorities, and placement bounds for feedback, filtering, bypass parts and connectors. Use `layout.validate_layout` and keep readback and connectivity checks enabled.
- Keep the schematic and PCB in one EPRJ3 per requested design. Temporary native projects must leave the editor's default project directory once the owned session closes. Use new output folders for separate requested revisions and keep existing user projects untouched.
- Verify changed topologies with `python -m unittest -v`. For editor changes, generate both ECG samples, inspect the native schematic and PCB previews, check the relocated PCB in the editor, and inspect the exported dimensions, drills and placements.
- Keep power and digital routes away from sensitive inputs where the topology allows. Report layout and export checks separately from measured electrical behavior. This ECG design is for simulator bench use.
