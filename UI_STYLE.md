# Desktop presentation

The v0.5.0 interface follows the supplied design.md and cgyro-plot-tools v0.3.7.
Reference commit and file provenance are in third_party/ui-paper-reference.json.
This update changes desktop presentation only. Scientific plotting, normalization,
interpolation, DMD, frequency statistics, input defaults and export defaults are unchanged.

## Visual system

Light mode uses paper #f7f6f3, ink #37352f, hover #efedea, separators #e9e7e4,
link #2eaadc, error #eb5757, and white document/figure surfaces. Dark mode retains
the existing Radix Slate/Blue scales. UI colors never enter scientific plots.

Use 12/14/16 px for secondary, body and title text. Use normal/bold weight to
establish hierarchy, 4 px spacing increments, left alignment, and no decorative
shadows, animation or nonfunctional drag handles. Dividers use 0.5 logical px;
native surface outlines approximate half-pixel coverage through a softened
device-pixel line. Tk/X11 ultimately rasterizes to whole device pixels.

Controls, action menus and value menus share the native Tk menu presentation
from the nonlinear tool. Enabled, disabled, hover, focus and selected states
remain distinct. Menus use their natural content width and retain whole-row
selection. Checkboxes render ticks without depending on a symbol font.

## Page structure

- Submit: input and scan axes beside the editable input file. Optional Slurm
  resources expand in place. Templates, attached files and configuration
  save/load are under the input toolbar's More menu.
- Plot: source controls above a resizable diagnostic/preview split. Diagnostics
  can be searched in Chinese or English and collapsed by group. Filtering and
  collapsing preserve selection and parameter values.
- Export: page selection/order and format settings beside a resizable preview.
  Add PDF and export remain visible; refresh/select all/clear are under More.
- Language and settings remain available in the compact top bar. Workspace
  actions and help are accessible through the global More menu.

Read-only choices use native menu buttons. The scan x-axis and PNG DPI retain
editable entries for custom values. Model tokens, callbacks, dynamic choices,
saved workspaces and language preferences remain unchanged.

## Verification

Linux native Tk: 53 unit/regression tests; real mouse and keyboard menu
opening/selection/Escape; disabled and empty selectors; language roundtrip;
custom scientific entries; scan configuration and independent axes; collapsible
resources and linked-parameter layout; diagnostic filtering without selection
loss; real PDF/PNG/SVG/NPZ export and workspace restore.

Actual windows inspected at 1120x760, 1280x900 and 1920x1080, with Chinese/English
and light/dark checks. Windows and macOS native popup visuals were not verified.
