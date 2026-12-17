
"""
PythonPart for Klempirke vyrobky - PolylineInput
"""
import math
import os
import importlib
from pathlib import Path

from cmath import pi
from string import Template
from unittest import result



import NemAll_Python_Geometry as AllplanGeo
import NemAll_Python_BaseElements as AllplanBaseElements
import NemAll_Python_BasisElements as AllplanBasisEle
import NemAll_Python_Palette as AllplanPalette
from BuildingElementService import BuildingElementService
from BuildingElementPaletteService import BuildingElementPaletteService
from StringTableService import StringTableService

from ScriptObjectInteractors.SingleElementSelectInteractor import \
    SingleElementSelectInteractor, SingleElementSelectResult

from BaseScriptObject import BaseScriptObject, BaseScriptObjectData
from BuildingElement import BuildingElement
from CreateElementResult import CreateElementResult
from PythonPartUtil import PythonPartUtil
from BuildingElementAttributeList import BuildingElementAttributeList
from TypeCollections.ModelEleList import ModelEleList
from TypeCollections.HandleList import HandleList
from Utils.HandleCreator.PointListHandlesCreator import PointListHandlesCreator
from Utils.HandleCreator.HandleCreator import HandleCreator


modul = importlib.import_module("allplan-cz.SubScripts.PolylineInteractor")
try:
    # In modification loops Allplan may keep module cache alive; force reload
    # so debugging/fixes in SubScripts/PolylineInteractor.py are applied.
    modul = importlib.reload(modul)
except Exception:
    pass
PolylineInteractor = modul.PolylineInteractor
PolylineInteractorResult = modul.PolylineInteractorResult


def check_allplan_version(build_ele: BuildingElement, version: float) -> bool:
    """Called when the PythonPart is started to check, if the current
    Allplan version is supported.

    Args:
        build_ele: building element with the parameter properties
        version: current Allplan version

    Returns:
        True if current Allplan version is supported and PythonPart script can be run, False otherwise
    """
    return True

def create_script_object(build_ele : BuildingElement, script_object_data: BaseScriptObjectData) -> BaseScriptObject:
    """ Creation of the script object

    Args:
        build_ele: building element with the parameter properties
        script_object_data: script object data

    Returns:
        created script object
    """
    return SheetMetalElements(build_ele, script_object_data)

class SheetMetalElements(BaseScriptObject):
    """ Implementation of the script object class
    Args:
        build_ele: building element with the parameter properties
        script_object_data: script object data

    Returns:
        created script object
    """
    MIRROR_CUT_PLANE_START = "MirrorCutPlaneStart"

    def __init__(self, build_ele: BuildingElement, script_object_data: BaseScriptObjectData):
        """Initialise the SheetMetalElements script object.

        Args:
            build_ele: the BuildingElement instance provided by the PythonPart framework
            script_object_data: auxiliary data (co‑ordinate input, modification state)
        """
        super().__init__(script_object_data)
        self.build_ele = build_ele
        # prepare localisation tables
        self.local_str_table, self.global_str_table = self.build_ele.get_string_tables()

        self.com_prop = self.build_ele.CommonProp.value
        self.is_modification_mode = self.modification_ele_list.is_modification_element()
        self.point_list = []
        self.doc = self.coord_input.GetInputViewDocument()
        self.closed_path = self.build_ele.Closed_path.value
        # if a Boolean flag gets set when a boolean subtraction error occurs we
        # want to behave as if the user had chosen a closed path – no start/end
        # trims and the associated handles are hidden.  The flag is cleared at
        # the beginning of each new execution so a later successful geometry
        # rebuild will restore the cuts.
        self.cut_ends_disabled = False
        self._handle_dragging = False  # True during live handle drag, reset before final execute

        self.start_angle_vertical = self.build_ele.Start_angle_vertical.value

        self.selection_result = SingleElementSelectResult()
        self.cached_profile_data = None  # (profile, referencepoint, sizex, sizey)
        self.cached_symbolpath = None
        self.cached_png_name = None  # PYP-relative filename of the last generated profile PNG
        self._trim_controls_locked = None
        self._initial_preview_refreshed = False
        self.filename = None
        # Append-mode state for "continue path"
        self._append_mode = False
        self._append_base_points_global: list[AllplanGeo.Point3D] = []
        self._append_base_points_local: list[AllplanGeo.Point3D] = []
        # Prepend-mode state for "add before start"
        self._prepend_mode = False
        self._prepend_base_points_global: list[AllplanGeo.Point3D] = []
        self._prepend_base_points_local: list[AllplanGeo.Point3D] = []
        self._prepend_anchor_global = None
        # One-shot override for CreateElementResult placement point to avoid
        # unwanted translation jumps after append/prepend in non-modification mode.
        self._forced_placement_point = None



        # Uložit coord_input z script_object_data
        # Support both possible attribute names used in various examples:
        # - coord_input_result (older scripts)
        # - coord_input (BaseScriptObjectData dataclass)
        if hasattr(script_object_data, 'coord_input_result'):
            self.coord_input = script_object_data.coord_input_result
        elif hasattr(script_object_data, 'coord_input'):
            self.coord_input = script_object_data.coord_input
        else:
            self.coord_input = None

        if self.coord_input is not None:
            try:
                self.doc = self.coord_input.GetInputViewDocument()
            except Exception:
                # keep existing doc if call fails
                pass

        if not self.is_modification_mode:
            self.polyline_input = PolylineInteractorResult()

        # prepare palette service so we can force updates later
        try:
            # use the local string table for palette translation if available
            sts = StringTableService()
            self.build_ele_service = BuildingElementService()
            pyp_file = str(Path(self.build_ele.pyp_file_path) / Path(self.build_ele.pyp_file_name).name)
            result, self.build_ele_script, self.build_ele_list, self.control_props_list, \
                self.build_ele_composite, part_name, self.file_name = \
                self.build_ele_service.read_data_from_pyp(
                    pyp_file,
                    sts.str_table,
                    False,
                    sts.material_str_table
                )
            self.palette_service = BuildingElementPaletteService(
                self.build_ele_list,
                self.build_ele_composite,
                self.build_ele_script,
                self.control_props_list,
                self.file_name
            )
            self.palette_service.show_palette(part_name)
        except Exception:
            # palette service optional; ignore if setup fails
            self.palette_service = None


    def start_input(self):
        """ Start the point input
        """
        if self.is_modification_mode:
            return

        # Pre-generate profile picture immediately on startup
        try:
            self.read_profile_symbol()
        except Exception:
            pass

        self.script_object_interactor = PolylineInteractor(
            interactor_result = self.polyline_input,
            preview_function = self.on_preview_draw,
            z_coord_input = True
        )




    def start_next_input(self):
        """Start the next point input
        """
        self.script_object_interactor = None
        global_points = self.polyline_input.input_polyline.Points
        if not global_points:
            return

        merged_global = None
        prepend_anchor = None

        start_point = global_points[0]

        # 1. Uložíme lokální body (první bod bude 0,0,0)
        local_points = []
        ref_x, ref_y, ref_z = start_point.X, start_point.Y, start_point.Z

        # placement_mat = self.build_ele.get_insert_matrix()
        # local_points = global_points
        # for point in local_points:
        #     local_p = point * placement_mat.Reverse()
        #     local_points.append(local_p)

        for p in global_points:

            local_p = AllplanGeo.Point3D(p.X - ref_x, p.Y - ref_y, p.Z - ref_z)
            local_points.append(local_p)

        # Uložíme do lokálního parametru - toto je ten HLAVNÍ parametr
        # If append_mode is active, merge with existing base points
        if self._append_mode and self._append_base_points_global:
            merged_global = self._merge_polylines(self._append_base_points_global, global_points)
            # Recompute local points from merged_global
            ref_x, ref_y, ref_z = merged_global[0].X, merged_global[0].Y, merged_global[0].Z
            merged_local = [AllplanGeo.Point3D(p.X - ref_x, p.Y - ref_y, p.Z - ref_z) for p in merged_global]
            self.build_ele.PolylinePoints_local.value = merged_local
            self.build_ele.PolylinePoints_global.value = merged_global
            # In modification mode, placement is handled by insert matrix;
            # forcing placement point would shift the element.
            if not self.is_modification_mode:
                self._forced_placement_point = merged_global[0]
            # clear append state
            self._append_mode = False
            self._append_base_points_global = []
            self._append_base_points_local = []
        elif self._prepend_mode and self._prepend_base_points_global:
            # Reverse new input points so they are prepended in click order
            reversed_new = list(reversed(global_points)) if global_points is not None else []
            merged_global = self._merge_polylines(reversed_new, self._prepend_base_points_global)
            # Recompute local points from merged_global, but keep the original
            # insertion anchor (old start) so repeated prepend edits do not shift.
            prepend_anchor = self._prepend_anchor_global if self._prepend_anchor_global is not None else merged_global[0]
            try:
                mg0 = merged_global[0] if merged_global else None
                print(f"prepend start_next_input: global_in={len(global_points)}, merged={len(merged_global)}, anchor=({prepend_anchor.X:.6f},{prepend_anchor.Y:.6f},{prepend_anchor.Z:.6f}), merged0={(mg0.X, mg0.Y, mg0.Z) if mg0 else None}")
            except Exception:
                pass
            ref_x, ref_y, ref_z = prepend_anchor.X, prepend_anchor.Y, prepend_anchor.Z
            merged_local = [AllplanGeo.Point3D(p.X - ref_x, p.Y - ref_y, p.Z - ref_z) for p in merged_global]
            self.build_ele.PolylinePoints_local.value = merged_local
            self.build_ele.PolylinePoints_global.value = merged_global
            # In modification mode, placement is handled by insert matrix;
            # forcing placement point would shift the element.
            if not self.is_modification_mode:
                self._forced_placement_point = prepend_anchor
            # clear prepend state
            self._prepend_mode = False
            self._prepend_base_points_global = []
            self._prepend_base_points_local = []
            self._prepend_anchor_global = None
        else:
            self.build_ele.PolylinePoints_local.value = local_points

        # (Volitelné) Uložíme i globální pro info, ale nepoužíváme je pro výpočet
        if merged_global:
            self.build_ele.PolylinePoints_global.value = merged_global
        else:
            self.build_ele.PolylinePoints_global.value = global_points

        # 2. Uložíme start point pro první běh execute (než Allplan vytvoří objekt)
        # If we just merged during append, ensure the first run start point is the
        # first point of the merged (global) polyline so placement uses the
        # original starting coordinate instead of the last input point.
        if prepend_anchor is not None:
            self.first_run_start_point = prepend_anchor
        elif merged_global:
            self.first_run_start_point = merged_global[0]
        else:
            self.first_run_start_point = start_point

    def _merge_polylines(self, base_points: list, new_points: list, tol: float = 1e-6) -> list:
        """Merge two polylines (global points), deduplicate the join point within tolerance.

        Args:
            base_points: existing global points
            new_points: newly input global points
            tol: distance tolerance to consider points identical

        Returns:
            merged list of AllplanGeo.Point3D
        """
        if not base_points:
            return list(new_points)
        if not new_points:
            return list(base_points)

        def same(a: AllplanGeo.Point3D, b: AllplanGeo.Point3D) -> bool:
            dx = a.X - b.X
            dy = a.Y - b.Y
            dz = a.Z - b.Z
            return (dx*dx + dy*dy + dz*dz) <= tol*tol

        merged = list(base_points)
        # if the last of base equals first of new, skip duplicate
        if same(base_points[-1], new_points[0]):
            merged.extend(new_points[1:])
        else:
            merged.extend(new_points)

        return merged

    def on_control_event(self, event_id):
        """Handle palette control events triggered by the user.

        The method is called by the framework when a palette button is pressed.
        It updates parameters such as reference point or resets cache when the
        profile symbol is re‑loaded.

        Args:
            event_id: identifier of the control event

        Returns:
            True to indicate the event was processed
        """
        should_refresh_profile = False

        match event_id:

            case self.build_ele.CENTER_OF_GRAVITY:
                self.build_ele.RefPointId.value = 0

            case self.build_ele.CENTER_OF_GRAVITY_SELECTED:
                self.build_ele.RefPointId.value = AllplanPalette.RefPointPosition.eCenterCenter
            case self.build_ele.READ_PROFILE:
                # RESETOVAT CACHE před načtením nového profilu
                self.cached_profile_data = None
                self.cached_symbolpath = None
                self.cached_png_name = None
                should_refresh_profile = True
            case self.build_ele.PROFILE_USE_LIBRARY:
                self.build_ele.ProfileMode.value = 0
                self.cached_profile_data = None
                self.cached_symbolpath = None
                self.cached_png_name = None
                should_refresh_profile = True
            case self.build_ele.PROFILE_RECTANGLE:
                self.build_ele.ProfileMode.value = 1
                self.cached_profile_data = None
                self.cached_symbolpath = None
                self.cached_png_name = None
                should_refresh_profile = True
            case self.build_ele.PROFILE_CIRCLE:
                self.build_ele.ProfileMode.value = 2
                self.cached_profile_data = None
                self.cached_symbolpath = None
                self.cached_png_name = None
                should_refresh_profile = True
            case self.build_ele.CONTINUE_PATH:
                print(f"on_control_event: CONTINUE_PATH pressed, event_id={event_id}")
                # Start append-mode: prepare base points and re-open polyline input
                # Prefer building the global coordinates from the stored LOCAL points
                # because some flows write an incomplete PolylinePoints_global.
                base_global = None
                try:
                    local_pts = list(self.build_ele.PolylinePoints_local.value) if getattr(self.build_ele, 'PolylinePoints_local', None) is not None else []
                except Exception:
                    local_pts = []

                if local_pts and len(local_pts) >= 2:
                    placement_mat = AllplanGeo.Matrix3D()
                    if self.is_modification_mode:
                        # map local->global using the insert matrix when in modification mode
                        placement_mat = self.build_ele.get_insert_matrix()
                    else:
                        # for new creations use the reference first run point if available
                        if hasattr(self, 'first_run_start_point') and self.first_run_start_point is not None:
                            sp = self.first_run_start_point
                            placement_mat.SetTranslation(AllplanGeo.Vector3D(sp.X, sp.Y, sp.Z))
                    try:
                        base_global = [p * placement_mat for p in local_pts]
                    except Exception:
                        base_global = None
                # fallback to explicit global parameter if local was not usable
                if not base_global or len(base_global) < 2:
                    try:
                        base_global = list(self.build_ele.PolylinePoints_global.value) if getattr(self.build_ele, 'PolylinePoints_global', None) is not None else None
                    except Exception:
                        base_global = None

                if base_global and len(base_global) >= 2:
                    if getattr(self, 'coord_input', None) is None:
                        # coord_input not available when the part is not running in interactive input mode
                        print(self.tr(1200, "Coordinate input not available. Open the PythonPart in input mode (start or edit) and then press 'Pokračovat v trase'."))
                        return True

                    # Debug info: lengths and sample coords
                    try:
                        local_len = len(self.build_ele.PolylinePoints_local.value) if getattr(self.build_ele, 'PolylinePoints_local', None) is not None else 0
                    except Exception:
                        local_len = 0
                    try:
                        global_len = len(self.build_ele.PolylinePoints_global.value) if getattr(self.build_ele, 'PolylinePoints_global', None) is not None else 0
                    except Exception:
                        global_len = 0
                    print(f"Starting append-mode polyline input (coord_input present). base_global_len={len(base_global)}, PolylinePoints_local_len={local_len}, PolylinePoints_global_len={global_len}, is_modification_mode={self.is_modification_mode}")
                    self._append_mode = True
                    self._append_base_points_global = list(base_global)
                    # create a fresh interactor result and start input
                    self.polyline_input = PolylineInteractorResult()
                    self.script_object_interactor = PolylineInteractor(
                        interactor_result=self.polyline_input,
                        preview_function=self.on_preview_draw,
                        z_coord_input=True,
                        allow_single_point=True,
                        single_point_anchor=base_global[-1]
                    )
                    try:
                        self.script_object_interactor.start_input(self.coord_input)
                    except Exception:
                        # best-effort: framework may manage input lifecycle; ignore if start fails
                        pass
            case self.build_ele.START_PATH:
                # Start prepend-mode: prepare base points and re-open polyline input for points before existing path
                # Build global coordinates from local as preferred (same logic as CONTINUE_PATH)
                base_global = None
                try:
                    local_pts = list(self.build_ele.PolylinePoints_local.value) if getattr(self.build_ele, 'PolylinePoints_local', None) is not None else []
                except Exception:
                    local_pts = []

                if local_pts and len(local_pts) >= 2:
                    placement_mat = AllplanGeo.Matrix3D()
                    if self.is_modification_mode:
                        placement_mat = self.build_ele.get_insert_matrix()
                    else:
                        if hasattr(self, 'first_run_start_point') and self.first_run_start_point is not None:
                            sp = self.first_run_start_point
                            placement_mat.SetTranslation(AllplanGeo.Vector3D(sp.X, sp.Y, sp.Z))
                    try:
                        base_global = [p * placement_mat for p in local_pts]
                    except Exception:
                        base_global = None
                if not base_global or len(base_global) < 2:
                    try:
                        base_global = list(self.build_ele.PolylinePoints_global.value) if getattr(self.build_ele, 'PolylinePoints_global', None) is not None else None
                    except Exception:
                        base_global = None

                if base_global and len(base_global) >= 2:
                    if getattr(self, 'coord_input', None) is None:
                        print(self.tr(1200, "Coordinate input not available. Open the PythonPart in input mode (start or edit) and then press 'Přidat před začátek'."))
                        return True

                    try:
                        local_len = len(self.build_ele.PolylinePoints_local.value) if getattr(self.build_ele, 'PolylinePoints_local', None) is not None else 0
                    except Exception:
                        local_len = 0
                    try:
                        global_len = len(self.build_ele.PolylinePoints_global.value) if getattr(self.build_ele, 'PolylinePoints_global', None) is not None else 0
                    except Exception:
                        global_len = 0
                    print(f"Starting prepend-mode polyline input. base_global_len={len(base_global)}, PolylinePoints_local_len={local_len}, PolylinePoints_global_len={global_len}, is_modification_mode={self.is_modification_mode}")

                    self._prepend_mode = True
                    self._prepend_base_points_global = list(base_global)
                    # Keep prepend anchor stable across repeated prepends:
                    # derive global origin of local coordinates from first local/global pair,
                    # not from current first path point.
                    stable_anchor = None
                    try:
                        if local_pts and len(local_pts) >= 1 and base_global and len(base_global) >= 1:
                            lp0 = local_pts[0]
                            gp0 = base_global[0]
                            stable_anchor = AllplanGeo.Point3D(gp0.X - lp0.X, gp0.Y - lp0.Y, gp0.Z - lp0.Z)
                    except Exception:
                        stable_anchor = None

                    self._prepend_anchor_global = stable_anchor if stable_anchor is not None else base_global[0]
                    try:
                        a = self._prepend_anchor_global
                        b0 = base_global[0]
                        print(f"prepend stable anchor selected: anchor=({a.X:.6f},{a.Y:.6f},{a.Z:.6f}), base0=({b0.X:.6f},{b0.Y:.6f},{b0.Z:.6f})")
                    except Exception:
                        pass
                    self.polyline_input = PolylineInteractorResult()
                    self.script_object_interactor = PolylineInteractor(
                        interactor_result=self.polyline_input,
                        preview_function=self.on_preview_draw,
                        z_coord_input=True,
                        allow_single_point=True,
                        single_point_anchor=base_global[0]
                    )
                    try:
                        self.script_object_interactor.start_input(self.coord_input)
                    except Exception:
                        pass

        current_symbol = self.build_ele.SymbolName.value
        current_mirror = self.build_ele.Mirror.value
        if self.cached_symbolpath != (current_symbol, current_mirror):
            should_refresh_profile = True

        if should_refresh_profile:
            try:
                self.read_profile_symbol()
            except Exception:
                pass
            if getattr(self, 'palette_service', None) is not None:
                self.palette_service.update_palette(-1, False)

        return True

    def modify_element_property(self, _name: str, _value) -> bool:
        """Handle direct palette value changes.

        Refresh profile preview immediately when profile-related values change,
        even before any path polyline is drawn.
        """
        refresh_profile = False
        refresh_trims = False

        if _name == "StartPathHandleClickCounter":
            print(f"handle trigger: StartPathHandleClickCounter={_value}")
            self.on_control_event(self.build_ele.START_PATH)
            return True

        if _name == "ContinuePathHandleClickCounter":
            print(f"handle trigger: ContinuePathHandleClickCounter={_value}")
            self.on_control_event(self.build_ele.CONTINUE_PATH)
            return True

        if _name in {"SymbolName", "Mirror", "MaxChordLength", "UseDefaultProfile", "ProfileMode", "CircleDiameter", "DefaultProfileWidth", "DefaultProfileHeight"}:
            self.cached_profile_data = None
            self.cached_symbolpath = None
            self.cached_png_name = None

            try:
                self.read_profile_symbol()
                refresh_profile = True
            except Exception:
                refresh_profile = False

        if _name in {
            "Closed_path",
            "PolylinePoints_local",
            "Start_offset",
            "End_offset",
            "Start_angle_horizontal",
            "End_angle_horizontal",
        }:
            refresh_trims = self._apply_closed_path_trim_rules()

        return refresh_profile or refresh_trims

    def _is_path_closed(self, points: list | None = None) -> bool:
        """Return True when path is closed by checkbox or by equal end points."""
        if self.build_ele.Closed_path.value:
            return True

        pts = points if points is not None else self.build_ele.PolylinePoints_local.value
        if not pts or len(pts) < 2:
            return False

        first = pts[0]
        last = pts[-1]
        return first.X == last.X and first.Y == last.Y and first.Z == last.Z

    def _apply_closed_path_trim_rules(self, points: list | None = None) -> bool:
        """Force offsets/angles to zero and lock related controls for closed paths."""
        is_closed = self._is_path_closed(points)
        changed = False

        if is_closed:
            if self.build_ele.Start_offset.value != 0:
                self.build_ele.Start_offset.value = 0
                changed = True
            if self.build_ele.End_offset.value != 0:
                self.build_ele.End_offset.value = 0
                changed = True
            if self.build_ele.Start_angle_horizontal.value != 0:
                self.build_ele.Start_angle_horizontal.value = 0
                changed = True
            if self.build_ele.End_angle_horizontal.value != 0:
                self.build_ele.End_angle_horizontal.value = 0
                changed = True

        if self._trim_controls_locked is None or self._trim_controls_locked != is_closed:
            self._trim_controls_locked = is_closed
            changed = True

        enable_condition = "False" if is_closed else "True"
        for value_name in (
            "Start_offset",
            "End_offset",
            "Start_angle_horizontal",
            "End_angle_horizontal",
        ):
            try:
                self.control_props_util.set_enable_condition(value_name, enable_condition)
            except Exception:
                pass

        return changed

    def create_default_profile(self) -> tuple:
        """Create default rectangular profile as fallback.

        The default profile size can be configured in the PYP using the
        parameters `DefaultProfileWidth` and `DefaultProfileHeight` (length
        values). If the parameters are missing or invalid, falls back to
        200×20 mm.

        Returns:
            Tuple of (elements, ref_rect, reference_point, size_x, size_y)
        """
        # Fallback defaults
        default_w = 200
        default_h = 20

        # Read values from PYP parameters if available, otherwise use defaults
        try:
            size_x = float(self.build_ele.DefaultProfileWidth.value)
        except Exception:
            size_x = default_w
        try:
            size_y = float(self.build_ele.DefaultProfileHeight.value)
        except Exception:
            size_y = default_h

        half_x = size_x / 2.0

        profile_points = [
            AllplanGeo.Point3D(-half_x, 0, 0),
            AllplanGeo.Point3D(half_x, 0, 0),
            AllplanGeo.Point3D(half_x, size_y, 0),
            AllplanGeo.Point3D(-half_x, size_y, 0),
            AllplanGeo.Point3D(-half_x, 0, 0)
        ]
        polyline3d = AllplanGeo.Polyline3D(profile_points)
        elements = polyline3d
        ref_rect = polyline3d
        reference_point = AllplanGeo.Point3D(0, 0, 0)

        return elements, ref_rect, reference_point, size_x, size_y

    def create_circular_profile(self) -> tuple:
        """Create circular profile as fallback using `CircleDiameter` from PYP.

        Returns:
            Tuple (elements, ref_rect, reference_point, size_x, size_y)
        """
        default_d = 50.0
        try:
            diameter = float(self.build_ele.CircleDiameter.value)
        except Exception:
            diameter = default_d

        radius = diameter / 2.0
        # approximate circle with 64 segments
        segments = 64
        pts = []
        for i in range(segments):
            theta = 2.0 * pi * i / segments
            x = radius * math.cos(theta)
            y = radius * math.sin(theta)
            pts.append(AllplanGeo.Point3D(x, y, 0))
        # close
        if pts:
            pts.append(pts[0])

        poly = AllplanGeo.Polyline3D(pts)
        elements = poly
        ref_rect = poly
        reference_point = AllplanGeo.Point3D(0, 0, 0)
        size_x = diameter
        size_y = diameter
        return elements, ref_rect, reference_point, size_x, size_y

    def read_profile_symbol(self) -> tuple:
        """Read 2D symbol from library and convert to 3D polyline profile

        Returns:
            Polyline3D profile from symbol geometry
        """
        symbolpath = self.build_ele.SymbolName.value
        mirror_value = self.build_ele.Mirror.value

        # Profile mode: 0 = library, 1 = rectangle (default), 2 = circle
        profile_mode = getattr(self.build_ele, 'ProfileMode', None)
        if profile_mode is not None:
            try:
                pmode = int(self.build_ele.ProfileMode.value)
            except Exception:
                pmode = 0
        else:
            pmode = None

        # Support legacy UseDefaultProfile flag (keeps backward compatibility)
        if getattr(self.build_ele, 'UseDefaultProfile', None) and self.build_ele.UseDefaultProfile.value:
            pmode = 1

        if pmode == 1:
            elements, ref_rect, reference_point, size_x, size_y = self.create_default_profile()
            # generate default rectangle PNG in PYP folder when possible
            try:
                pyp_dir = getattr(self.build_ele, 'pyp_file_path', None)
                if pyp_dir:
                    png_target = Path(pyp_dir) / "default_profile_rectangle"
                else:
                    png_target = Path(__file__).with_suffix('')
                png_name = self.generate_profile_png([elements], str(png_target))
                if png_name:
                    self.build_ele.ProfilePicture.value = png_name
                    self.cached_png_name = png_name
            except Exception:
                pass
            return elements, ref_rect, reference_point, size_x, size_y
        if pmode == 2:
            elements, ref_rect, reference_point, size_x, size_y = self.create_circular_profile()
            # generate default circle PNG in PYP folder when possible
            try:
                pyp_dir = getattr(self.build_ele, 'pyp_file_path', None)
                if pyp_dir:
                    png_target = Path(pyp_dir) / "default_profile_circle"
                else:
                    png_target = Path(__file__).with_suffix('')
                png_name = self.generate_profile_png([elements], str(png_target))
                if png_name:
                    self.build_ele.ProfilePicture.value = png_name
                    self.cached_png_name = png_name
            except Exception:
                pass
            return elements, ref_rect, reference_point, size_x, size_y

        # CACHE: Pokud již máme načtený stejný profil, vraťte cache
        if (self.cached_symbolpath == (symbolpath, mirror_value) and
            self.cached_profile_data is not None):
            if self.cached_png_name:
                self.build_ele.ProfilePicture.value = self.cached_png_name
            return self.cached_profile_data

        try:
            # Get symbol path from parameter
            symbol_path = self.build_ele.SymbolName.value

            if not symbol_path:
                # print("⚠ No symbol path specified")
                return self.create_default_profile()

            # print(f"📂 Loading symbol: {symbol_path}")
            self.filename = Path(symbol_path).stem

            # Create placement matrix
            placement_mat = AllplanGeo.Matrix3D()

            # Create LibraryElementProperties
            lib_ele_prop = AllplanBasisEle.LibraryElementProperties(
                fullPathName = symbol_path,
                elementType = AllplanBasisEle.LibraryElementType.eSymbol,
                placementMatrix = placement_mat
            )


            # Create LibraryElement
            lib_ele = AllplanBasisEle.LibraryElement(lib_ele_prop)

            minmax_points = lib_ele.GetMinMax(self.doc)
            center = minmax_points.GetCenter()
            reference_point = center
            size_x = minmax_points.GetSizeX()
            size_y = minmax_points.GetSizeY()

            elements = []
            for element in lib_ele.GetGeometryElements(self.doc):
                # print(f"---------------------------------------------------🔍 Found geometry element: {element}")
                if isinstance(element, (AllplanGeo.Polyline3D,AllplanGeo.Polygon3D,AllplanGeo.Arc3D,AllplanGeo.Line3D,AllplanGeo.BSpline3D,
                                        AllplanGeo.Ellipsoid3D,AllplanGeo.Spline3D)):
                    # print("Geometrie je 3D")
                    elements.append(element)

                elif isinstance(element, (AllplanGeo.Polyline2D, AllplanGeo.Arc2D, AllplanGeo.Line2D,AllplanGeo.BSpline2D,AllplanGeo.Spline2D)):
                    # print("Geometrie je 2D, převod na 3D")

                    if isinstance(element, AllplanGeo.Arc2D) or isinstance(element, AllplanGeo.BSpline2D) or isinstance(element, AllplanGeo.Spline2D):
                        # Převést arc na polyline s definovatelnou přesností
                        max_chord_length = self.build_ele.MaxChordLength.value
                        length = AllplanGeo.CalcLength(element)
                        divide = int(length / max_chord_length) + 1
                        print(f"Polygonizing arc with length {length:.2f} mm into {divide} segments (max_chord_length: {max_chord_length} mm)")

                        polyline = AllplanGeo.Polygonize(
                                element, divide
                            )

                        result = True if polyline else False
                        if result:
                            element = polyline
                        else:
                            print(f"Chyba při polygonizaci oblouku, ponechávám původní arc")
                            continue
                    _,converted_geo = AllplanGeo.ConvertTo3D(element, 0)
                    print(f"✅ Převod 2D geometrie na 3D se podařil: {element} -> {converted_geo}")
                    if converted_geo: # Kontrola, zda se převod povedl
                        elements.append(converted_geo)
            print(f"elements after processing: {elements}")
            # ensure profile segments are ordered so each next piece starts
            # where the previous one ended; supports polyline/polygon and line.
            if elements:
                def _chain_segments(segments):
                    """Reorder profile segments into a continuous chain.

                    Supported segment types are Polyline/Polygon (with ``Points``)
                    and Line3D (``GetStartPoint``/``GetEndPoint``).
                    """
                    if not segments:
                        return []

                    def _get_start_end(seg):
                        if hasattr(seg, 'Points'):
                            pts = seg.Points
                            if pts and len(pts) >= 2:
                                return pts[0], pts[-1]
                            return None, None
                        if isinstance(seg, AllplanGeo.Line3D):
                            return seg.GetStartPoint(), seg.GetEndPoint()
                        return None, None

                    def _points_equal(p1, p2, tol=1e-6):
                        return (
                            p1 is not None and p2 is not None and
                            abs(p1.X - p2.X) <= tol and
                            abs(p1.Y - p2.Y) <= tol and
                            abs(p1.Z - p2.Z) <= tol
                        )

                    def _reverse_segment(seg):
                        if hasattr(seg, 'Points'):
                            try:
                                seg.Reverse()
                                return seg
                            except Exception:
                                return AllplanGeo.Polyline3D(list(reversed(seg.Points)))
                        if isinstance(seg, AllplanGeo.Line3D):
                            start, end = seg.GetStartPoint(), seg.GetEndPoint()
                            return AllplanGeo.Line3D(end.X, end.Y, end.Z,
                                                     start.X, start.Y, start.Z)
                        return seg

                    rem = list(segments)
                    ordered = [rem.pop(0)]
                    while rem:
                        last = ordered[-1]
                        _, last_end = _get_start_end(last)
                        if last_end is None:
                            ordered.append(rem.pop(0))
                            continue

                        matched = False
                        for i, p in enumerate(rem):
                            start_pt, end_pt = _get_start_end(p)
                            if _points_equal(start_pt, last_end):
                                ordered.append(rem.pop(i))
                                matched = True
                                break
                            if _points_equal(end_pt, last_end):
                                rem[i] = _reverse_segment(p)
                                ordered.append(rem.pop(i))
                                matched = True
                                break
                        if not matched:
                            # no continuation found, just take the next piece
                            ordered.append(rem.pop(0))
                    return ordered

                chainables = [
                    e for e in elements
                    if hasattr(e, 'Points') or isinstance(e, AllplanGeo.Line3D)
                ]
                others = [
                    e for e in elements
                    if not (hasattr(e, 'Points') or isinstance(e, AllplanGeo.Line3D))
                ]
                chained = _chain_segments(chainables)
                elements = chained + others

            print (f"elements after chaining: {elements}")


            polygon = AllplanGeo.Polygon2D.CreateRectangle(AllplanGeo.Point2D(minmax_points.GetMin()),
                                                            AllplanGeo.Point2D(minmax_points.GetMax()))
            _,ref_rect = AllplanGeo.ConvertTo3D(polygon, 0)

            if self.build_ele.Mirror.value:
                elements_mirrored = []
                for element in elements:
                    axis = AllplanGeo.Axis2D(line=AllplanGeo.Line2D(0, 0, 0, 1))
                    element = AllplanGeo.Mirror(element, axis)
                    elements_mirrored.append(element)
                ref_rect_mirrored = AllplanGeo.Mirror(ref_rect, axis)
                result = (elements_mirrored,ref_rect_mirrored, reference_point, size_x, size_y)
                # elements_for_png = elements_mirrored  # mirror thumbnail disabled
            else:
                result = (elements, ref_rect, reference_point, size_x, size_y)
            elements_for_png = elements  # always use non-mirrored for thumbnail

            png_name = self.generate_profile_png(elements_for_png, symbol_path)
            if png_name and png_name != self.cached_png_name:
                self.build_ele.ProfilePicture.value = png_name
                self.cached_png_name = png_name
                if getattr(self, 'palette_service', None) is not None:
                    self.palette_service.update_palette(-1, False)
            elif png_name:
                self.build_ele.ProfilePicture.value = png_name
            self.cached_profile_data = result
            self.cached_symbolpath = (symbolpath, mirror_value)

            return result

        except Exception:
            # print(f"❌ Error loading symbol: {e}")
            return self.create_default_profile()


    def generate_profile_png(self, elements: list, symbol_path: str) -> str | None:
        """Generate a PNG thumbnail for the profile and save it in the PYP directory.

        Each profile+mirror combination gets its own persistent file derived from
        the profile stem name. Re-generation is skipped for existing files only
        when the user can write into the target location.

        Args:
            elements: chained 3D geometry elements forming the profile cross-section
            symbol_path: relative symbol path used to derive the PNG filename

        Returns:
            PYP-relative filename on success, None on failure.
        """
        try:
            from PIL import Image, ImageDraw  # type: ignore
        except ImportError:
            print("Pillow not installed – skipping PNG generation")
            return None

        try:
            sym_path = Path(symbol_path)
            png_path = sym_path.with_suffix('.png')

            # If symbol_path is relative, resolve from Allplan root
            if not png_path.is_absolute():
                allplan_root = Path(__file__).parents[3]
                png_path = allplan_root / png_path

            # Skip regeneration only when target is writable and the PNG already exists.
            # For locked folders we intentionally keep regenerating the shared cache file.
            target_is_writable = False
            if png_path.exists():
                target_is_writable = os.access(str(png_path), os.W_OK)
            else:
                target_is_writable = os.access(str(png_path.parent), os.W_OK)

            if target_is_writable and png_path.exists():
                return str(png_path)

            # Collect all 2D points (profile elements live in the XY plane)
            def _segment_points(geo):
                if hasattr(geo, 'Points'):
                    return list(geo.Points)
                if isinstance(geo, AllplanGeo.Line3D):
                    return [geo.GetStartPoint(), geo.GetEndPoint()]
                return []

            all_pts = []
            for element in elements:
                for pt in _segment_points(element):
                    all_pts.append((pt.X, pt.Y))

            if not all_pts:
                return None

            xs = [p[0] for p in all_pts]
            ys = [p[1] for p in all_pts]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            width_mm  = max_x - min_x
            height_mm = max_y - min_y

            if width_mm <= 0 or height_mm <= 0:
                return None

            MARGIN    = 20
            IMG_WIDTH = 500
            scale_x   = (IMG_WIDTH - 2 * MARGIN) / width_mm
            scale_y   = (IMG_WIDTH - 2 * MARGIN) / height_mm
            scale     = min(scale_x, scale_y)  # fit both axes into 500×500
            # img_height = max(1, int(height_mm * scale) + 2 * MARGIN)  # dynamická výška dle profilu
            img_height = 500

            content_width_px = width_mm * scale
            content_height_px = height_mm * scale
            offset_x = (IMG_WIDTH - content_width_px) / 2.0
            offset_y = (img_height - content_height_px) / 2.0

            def to_px(x: float, y: float):
                px = int((x - min_x) * scale + offset_x)
                py = int(img_height - ((y - min_y) * scale + offset_y))  # flip Y axis
                return (px, py)

            img  = Image.new('RGB', (IMG_WIDTH, img_height), color=(255, 255, 255))
            draw = ImageDraw.Draw(img)

            for element in elements:
                pts = _segment_points(element)
                if len(pts) < 2:
                    continue
                pixel_pts = [to_px(pt.X, pt.Y) for pt in pts]
                draw.line(pixel_pts, fill=(0, 0, 0), width=2)

            try:
                img.save(str(png_path))
                print(f"PNG preview saved:  {png_path}")
                return str(png_path)
            except PermissionError:
                local_app_data = os.getenv("LOCALAPPDATA")
                if local_app_data:
                    cache_dir = Path(local_app_data) / "Nemetschek" / "Allplan" / "ProfilePreviewCache"
                else:
                    cache_dir = Path.home() / "AppData" / "Local" / "Nemetschek" / "Allplan" / "ProfilePreviewCache"
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path = cache_dir / "profile_preview_cache.png"
                img.save(str(cache_path))
                print(f"PNG preview saved to user cache: {cache_path}")
                return str(cache_path)
            except OSError as exc:
                if getattr(exc, 'errno', None) == 13:
                    local_app_data = os.getenv("LOCALAPPDATA")
                    if local_app_data:
                        cache_dir = Path(local_app_data) / "Nemetschek" / "Allplan" / "ProfilePreviewCache"
                    else:
                        cache_dir = Path.home() / "AppData" / "Local" / "Nemetschek" / "Allplan" / "ProfilePreviewCache"
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    cache_path = cache_dir / "profile_preview_cache.png"
                    img.save(str(cache_path))
                    print(f"PNG preview saved to user cache: {cache_path}")
                    return str(cache_path)
                raise

        except Exception as exc:
            print(f"generate_profile_png failed: {exc}")
            return None

    def transform_profile(self, profile, normal_vector: AllplanGeo.Vector3D, second_ortho_vector: AllplanGeo.Vector2D, start_point: AllplanGeo.Point3D, offset_x, offset_y, start_offset) -> list:
        """Transform the profile to align with the path direction

        Args:
            profile: The profile to transform (can be a single geometry or a list)
            normal_vector: The normal vector of the path direction
            second_ortho_vector: The second orthogonal vector for vertical alignment
            start_point: The starting point of the path
            offset_x: Offset in X direction
            offset_y: Offset in Y direction
            start_offset: offset along the normal vector

        Returns:
            A list of transformed geometry objects (polylines, polygons, etc.)
        """
        eps = 1e-9

        def _dot(v1: AllplanGeo.Vector3D, v2: AllplanGeo.Vector3D) -> float:
            return v1.X * v2.X + v1.Y * v2.Y + v1.Z * v2.Z

        def _cross(v1: AllplanGeo.Vector3D, v2: AllplanGeo.Vector3D) -> AllplanGeo.Vector3D:
            return AllplanGeo.Vector3D(
                v1.Y * v2.Z - v1.Z * v2.Y,
                v1.Z * v2.X - v1.X * v2.Z,
                v1.X * v2.Y - v1.Y * v2.X
            )

        # Transform profile to align with path direction

        transformation_matrix_profile = AllplanGeo.Matrix3D()


        transformation_matrix_profile.SetTranslation(AllplanGeo.Vector3D(offset_x, offset_y, 0))
        transformation_matrix_profile.Rotation(
            AllplanGeo.Line3D(0, 0, 0, 1, 0, 0),
            AllplanGeo.Angle(pi/2)
        )



        tangent = AllplanGeo.Vector3D(normal_vector.X, normal_vector.Y, normal_vector.Z)
        if tangent.GetLength() < eps:
            return []
        tangent.Normalize()

        plane_vector = tangent.To2D
        plane_vector_len = plane_vector.GetLength()

        # Degenerate XY projection (vertical start): keep profile in XY plane
        # and rotate only by the second segment direction (bottom-edge reference).
        if plane_vector_len < eps:
            transformation_matrix_profile = AllplanGeo.Matrix3D()
            transformation_matrix_profile.SetTranslation(AllplanGeo.Vector3D(offset_x, offset_y, 0))

            if second_ortho_vector is not None and second_ortho_vector.GetLength() >= eps:
                ortho_plane_vector = AllplanGeo.Vector2D(second_ortho_vector)
            else:
                ortho_plane_vector = AllplanGeo.Vector2D(1, 0)
            if ortho_plane_vector.GetLength() < eps:
                ortho_plane_vector = AllplanGeo.Vector2D(1, 0)

            ortho_plane_angle = ortho_plane_vector.GetAngle()
            transformation_matrix_profile.Rotation(
                AllplanGeo.Line3D(0, 0, 0, 0, 0, 1),
                AllplanGeo.Angle(ortho_plane_angle + pi/2)
            )
        else:
            ortho_plane_vector = AllplanGeo.Vector2D(plane_vector)
            ortho_plane_vector.Orthogonal()
            if ortho_plane_vector.GetLength() < eps:
                ortho_plane_vector = AllplanGeo.Vector2D(0, 1)

            plane_vector_3d = AllplanGeo.Vector3D(plane_vector.X, plane_vector.Y, 0)
            if plane_vector_3d.GetLength() >= eps:
                plane_vector_3d.Normalize()

            dot_product = plane_vector_3d.DotProduct(tangent)
            dot_product = max(min(dot_product, 1.0), -1.0)

            vertical_angle = math.acos(dot_product)

            if abs(vertical_angle - pi/2) <= eps and second_ortho_vector is not None and second_ortho_vector.GetLength() >= eps:
                ortho_plane_vector = AllplanGeo.Vector2D(second_ortho_vector)
                ortho_plane_angle = ortho_plane_vector.GetAngle()
            else:
                ortho_plane_angle = None

            angle = plane_vector.GetAngle()

            transformation_matrix_profile.Rotation(
                AllplanGeo.Line3D(0, 0, 0, 0, 0, 1),
                AllplanGeo.Angle(pi/2) + angle
            )
            ortho_rotation_line = AllplanGeo.Line3D(0, 0, 0, ortho_plane_vector.X, ortho_plane_vector.Y, 0)

            if ortho_plane_angle is not None:
                transformation_matrix_profile.Rotation(
                    AllplanGeo.Line3D(0, 0, 0, 0, 0, 1),
                    AllplanGeo.Angle(pi/2) + ortho_plane_angle
                )

            if tangent.Z < 0:
                transformation_matrix_profile.Rotation(ortho_rotation_line, AllplanGeo.Angle(vertical_angle))
            else:
                transformation_matrix_profile.Rotation(ortho_rotation_line, AllplanGeo.Angle(-vertical_angle))



        translation_vector = AllplanGeo.Vector3D(start_point.X, start_point.Y, start_point.Z)

        transformation_matrix_profile.Translate(translation_vector)

        transformed_profile_list = []

        # Handle both single geometry and list of geometries
        geometries = profile if isinstance(profile, list) else [profile]

        for geo in geometries:
            if geo is None:
                continue
            try:
                transformed_geo = AllplanGeo.Transform(geo, transformation_matrix_profile)
                transformed_profile_list.append(transformed_geo)
            except Exception:
                try:
                    transformed_profile_list.append(geo * transformation_matrix_profile)
                except Exception:
                    pass


        return transformed_profile_list

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def _to_polyline_list(self, profile_list) -> AllplanGeo.Polyline3DList:
        """Convert arbitrary profile geometry into a Polyline3DList suitable
        for :func:`AllplanGeo.CreateSweptPolyhedron3D`.

        The original (brep‑based) implementation accepted almost any curve type,
        but for polyhedron creation we restrict everything to closed polylines.
        Polyhedron creation is stricter: only closed polylines are allowed.  This
        helper walks through the geometry returned by :meth:`transform_profile`
        and turns each piece into a closed :class:`Polyline3D` injection into a
        :class:`Polyline3DList`.
        """
        poly_list = AllplanGeo.Polyline3DList()
        max_chord_length = self.build_ele.MaxChordLength.value
        tol = 1e-6

        def _points_equal(p1, p2):
            return (
                p1 is not None and p2 is not None and
                abs(p1.X - p2.X) <= tol and
                abs(p1.Y - p2.Y) <= tol and
                abs(p1.Z - p2.Z) <= tol
            )

        def _segment_points(geo):
            if geo is None:
                return []
            if isinstance(geo, AllplanGeo.Polyline3D):
                return list(geo.Points)
            if isinstance(geo, AllplanGeo.Polygon3D):
                return list(geo.Points)
            if isinstance(geo, AllplanGeo.Line3D):
                return [geo.GetStartPoint(), geo.GetEndPoint()]
            if isinstance(geo, (AllplanGeo.Arc3D, AllplanGeo.BSpline3D, AllplanGeo.Spline3D)):
                length = AllplanGeo.CalcLength(geo)
                divide = int(length / max_chord_length) + 1
                pl = AllplanGeo.Polygonize(geo, divide) or None
                return list(pl.Points) if pl else []
            try:
                return list(geo.Points)  # type: ignore[attr-defined]
            except Exception:
                return []

        def _close_and_append(points_acc):
            if len(points_acc) < 2:
                return
            if not _points_equal(points_acc[0], points_acc[-1]):
                points_acc.append(points_acc[0])
            if len(points_acc) >= 4:  # at least 3 edges + closing point
                poly_list.append(AllplanGeo.Polyline3D(points_acc))

        geometries = profile_list if isinstance(profile_list, list) else [profile_list]
        merged_points = []
        for geo in geometries:
            pts = _segment_points(geo)
            if len(pts) < 2:
                continue

            if not merged_points:
                merged_points = list(pts)
            elif _points_equal(merged_points[-1], pts[0]):
                merged_points.extend(pts[1:])
            elif _points_equal(merged_points[-1], pts[-1]):
                merged_points.extend(list(reversed(pts[:-1])))
            elif _points_equal(merged_points[0], pts[-1]):
                merged_points = list(pts[:-1]) + merged_points
            elif _points_equal(merged_points[0], pts[0]):
                merged_points = list(reversed(pts[1:])) + merged_points
            else:
                _close_and_append(merged_points)
                merged_points = list(pts)

            if _points_equal(merged_points[0], merged_points[-1]):
                _close_and_append(merged_points)
                merged_points = []

        _close_and_append(merged_points)
        return poly_list

    def start_cut_plane(self, points) -> tuple:
        """start cutplane

        Args:
            points: path points from user input

        Returns:
            (AllplanGeo.Plane3D)
        """
        _,_,reference_point,size_x,_ = self.read_profile_symbol()
        start_offset = self.build_ele.Start_offset.value
        start_angle_horizontal = -self.build_ele.Start_angle_horizontal.value

        if len(points) < 2:
            return

        # Get start and second point for orientation
        firstpoint = points[0]
        secondpoint = points[1]

        first_coords = firstpoint.GetCoords()
        second_coords = secondpoint.GetCoords()

        # Calculate normal vector for profile orientation
        normal_vector = AllplanGeo.Vector3D(
            second_coords[0] - first_coords[0],
            second_coords[1] - first_coords[1],
            second_coords[2] - first_coords[2]
        )
        plane_vector = normal_vector.To2D

        ortho_plane_vector = AllplanGeo.Vector2D(plane_vector)
        ortho_plane_vector.Orthogonal()
        ortho_plane_vector_3d = AllplanGeo.Vector3D(ortho_plane_vector.X, ortho_plane_vector.Y, 0)

        vector_for_translation_to_refbox = AllplanGeo.Vector3D(ortho_plane_vector_3d.X, ortho_plane_vector_3d.Y, ortho_plane_vector_3d.Z)



        vector_for_translation_to_refbox.Normalize(-size_x/2+reference_point.X)


        rotation_matrix = AllplanGeo.Matrix3D()
        offset_start_translation= AllplanGeo.Matrix3D()

        if start_offset != 0:
            normal_vector.Normalize(-start_offset)
            offset_start_translation.SetTranslation(normal_vector)
            offset_point = points[0]*offset_start_translation
        else:
            offset_point = points[0]

        if ortho_plane_vector_3d.GetLength() != 0:
            ortho_plane_vector_3d.Normalize(size_x)


        rotation_matrix.Rotation(
        AllplanGeo.Line3D(offset_point.X, offset_point.Y, offset_point.Z, offset_point.X, offset_point.Y, offset_point.Z+1),
        AllplanGeo.Angle.FromDeg(start_angle_horizontal )
            )

        normal_vector *= rotation_matrix
        ortho_plane_vector_3d *= rotation_matrix
        if start_offset>0:
            normal_vector.Reverse()

        cut_plane = AllplanGeo.Plane3D(offset_point, normal_vector)
        line3d = AllplanGeo.Line3D(offset_point, ortho_plane_vector_3d)


        return cut_plane,line3d

    def end_cut_plane(self, points) -> tuple:
        """end cutplane

        Args:
            points: path points from user input

        Returns:
            (AllplanGeo.Plane3D)
        """
        _,_,reference_point,size_x,_ = self.read_profile_symbol()
        end_offset = self.build_ele.End_offset.value
        end_angle_horizontal = -self.build_ele.End_angle_horizontal.value

        if len(points) < 2:
            return

        # Get start and second point for orientation
        firstpoint = points[-2]
        secondpoint = points[-1]

        first_coords = firstpoint.GetCoords()
        second_coords = secondpoint.GetCoords()

        # Calculate normal vector for profile orientation
        normal_vector = AllplanGeo.Vector3D(
            second_coords[0] - first_coords[0],
            second_coords[1] - first_coords[1],
            second_coords[2] - first_coords[2]
        )
        plane_vector = normal_vector.To2D

        ortho_plane_vector = AllplanGeo.Vector2D(plane_vector)
        ortho_plane_vector.Orthogonal()
        ortho_plane_vector_3d = AllplanGeo.Vector3D(ortho_plane_vector.X, ortho_plane_vector.Y, 0)

        vector_for_translation_to_refbox = AllplanGeo.Vector3D(ortho_plane_vector_3d.X, ortho_plane_vector_3d.Y, ortho_plane_vector_3d.Z)



        vector_for_translation_to_refbox.Normalize(-size_x/2+reference_point.X)


        rotation_matrix = AllplanGeo.Matrix3D()
        offset_end_translation= AllplanGeo.Matrix3D()

        if end_offset != 0:
            normal_vector.Normalize(end_offset)
            offset_end_translation.SetTranslation(normal_vector)
            offset_point = points[-1]*offset_end_translation
        else:
            offset_point = points[-1]

        if ortho_plane_vector_3d.GetLength() != 0:
            ortho_plane_vector_3d.Normalize(size_x)


        rotation_matrix.Rotation(
        AllplanGeo.Line3D(offset_point.X, offset_point.Y, offset_point.Z, offset_point.X, offset_point.Y, offset_point.Z+1),
        AllplanGeo.Angle.FromDeg(end_angle_horizontal )
            )


        normal_vector *= rotation_matrix
        ortho_plane_vector_3d *= rotation_matrix
        if end_offset<0:
            normal_vector.Reverse()

        cut_plane = AllplanGeo.Plane3D(offset_point, normal_vector)
        line3d = AllplanGeo.Line3D(offset_point, ortho_plane_vector_3d)


        return cut_plane,line3d

    def tr(self, text_id: int, default: str) -> str:
        """Translate a string using the local table.

        Args:
            text_id: numeric id defined in language xml
            default: default english text
        """
        if hasattr(self, 'local_str_table') and self.local_str_table:
            return self.local_str_table.get_string(str(text_id), default)
        return default

    def prepare_path_points(self, pathpoints: list) -> list:
        closed_path = self.build_ele.Closed_path.value
        modified_points = list(pathpoints)  # Copy for modification
        first_point = modified_points[0]
        last_point = modified_points[-1]

        # compute midpoint between first and second path point (for later use)
        midpoint = None
        if len(pathpoints) >= 2:
            p0 = pathpoints[0]
            p1 = pathpoints[1]
            midpoint = AllplanGeo.Point3D(
                (p0.X + p1.X) / 2.0,
                (p0.Y + p1.Y) / 2.0,
                (p0.Z + p1.Z) / 2.0,
            )
        # midpoint variable now holds the halfway point or None if insufficient points

        # if user explicitly checks "closed path", we treat the start/end
        # behaviour exactly like the interactor does when the last click lands on
        # the first point: shift the first point to the midpoint of the first
        # segment and append that point at the end.  This gives a well‑formed
        # closed polyline with a clean normal vector computation.
        if closed_path and len(modified_points) >= 2 and midpoint is not None:
            modified_points.append(modified_points[0])  # duplicate the first point at the end
            modified_points[0] = midpoint
            modified_points.append(midpoint)
            return modified_points

        # fallback: if the path happened to be closed by clicking the last point
        # back onto the first, we already appended the duplicate above; now
        # convert it into the midpoint variant as well so normal vectors remain
        # valid.
        if (first_point.X == last_point.X and
            first_point.Y == last_point.Y and
            first_point.Z == last_point.Z) and midpoint is not None:
            modified_points[0] = midpoint
            modified_points.append(midpoint)

        return modified_points

    def _ends_distance(self, points: list) -> float:
        """Return Euclidean distance between first and last point in ``points``.

        Used for deciding when to restore start/end trims after they were
        temporarily disabled due to a previous subtraction failure.  If the
        user moves the ends sufficiently far apart we assume the problematic
        condition has gone away and the cuts can be re‑enabled.
        """
        if not points or len(points) < 2:
            return 0.0
        p0 = points[0]
        p1 = points[-1]
        dx = p0.X - p1.X
        dy = p0.Y - p1.Y
        dz = p0.Z - p1.Z
        return math.sqrt(dx*dx + dy*dy + dz*dz)

    def create_plan_outline(self, points: list) -> (ModelEleList | None):
        """Generate a 2D plan outline by hidden‑calculus of the swept geometry.

        Instead of manual offset computation we build the full 3D polyhedron
        and let :class:`AllplanGeo.HiddenCalculus` determine the visible/hidden
        edges when viewed from above.  The resulting line collection is
        returned in a :class:`ModelEleList` that can be displayed in a ground view.
        """
        if not points:
            return None

        # compute 3D geometry exactly as executed for element creation
        poly = self.resulting_geo(points)
        if poly is None:
            return None

        # configure hidden calculus for orthographic top‑view
        params = AllplanGeo.HiddenCalculationParameters()
        params.AdjacentEdgesMaxAngle = AllplanGeo.Angle.FromDeg(15)  # treat edges with small angle as adjacent to avoid hidden line breaks
        params.GetHiddenLines = False
        params.SetObserverMatrix(AllplanGeo.Point3D(0, 0, 1),
                                  AllplanGeo.Point3D(0, 0, 0))

        hc = AllplanGeo.HiddenCalculus()
        hc.Configure(params)
        mat = AllplanGeo.HiddenMaterial()
        hc.AddElement(poly, mat, 0)
        hc.Calculate()

        out_list = ModelEleList()
        for idx in range(hc.GetLinesCount()):
            line, result = hc.GetResultLine(idx)
            out_list.append_geometry_3d(line,self.com_prop)

        return out_list if len(out_list) > 0 else None

    def normal_vector_start(self, points) -> ModelEleList:
        """start vector of polyline

        Args:
            polyline: Current polyline from user input

        Returns:
            (AllplanGeo.Vector3D)
        """
        if len(points) < 2:
            return

        # Get start and second point for orientation
        startpoint = points[0]
        secondpoint = points[1]
        first_coords = startpoint.GetCoords()
        second_coords = secondpoint.GetCoords()

        # Calculate normal vector for profile orientation
        normal_vector = AllplanGeo.Vector3D(
            second_coords[0] - first_coords[0],
            second_coords[1] - first_coords[1],
            second_coords[2] - first_coords[2]
        )
        return normal_vector

    def _find_first_valid_tangent(self, points, eps: float = 1e-6):
        """Find first non-zero tangent vector along path points."""
        if points is None or len(points) < 2:
            return None

        for idx in range(len(points) - 1):
            p0 = points[idx]
            p1 = points[idx + 1]
            tangent = AllplanGeo.Vector3D(
                p1.X - p0.X,
                p1.Y - p0.Y,
                p1.Z - p0.Z
            )
            if tangent.GetLength() > eps:
                return tangent

        return None

    def _general_error_code(self):
        """Return a non-OK geometry error code compatible with current API."""
        enum = AllplanGeo.eGeometryErrorCode
        for name in ("eGeneralError", "eStructuralError", "eInvalidGeometry", "eFail"):
            if hasattr(enum, name):
                return getattr(enum, name)
        return enum.eOK

    def normal_vector_end(self, points) -> ModelEleList:
        """start vector of polyline

        Args:
            polyline: Current polyline from user input

        Returns:
            (AllplanGeo.Vector3D)
        """
        if len(points) < 2:
            return

        # Get start and second point for orientation
        endpoint = points[-2]
        secondendpoint = points[-1]
        first_coords = endpoint.GetCoords()
        second_coords = secondendpoint.GetCoords()

        # Calculate normal vector for profile orientation
        normal_vector = AllplanGeo.Vector3D(
            second_coords[0] - first_coords[0],
            second_coords[1] - first_coords[1],
            second_coords[2] - first_coords[2]
        )
        return normal_vector

    def second_ortho_vector(self, points) -> ModelEleList:
        """Reference XY direction from the second segment of the polyline.

        Args:
            points: Current polyline points from user input

        Returns:
            (AllplanGeo.Vector2D)
        """

        eps = 1e-9
        if len(points) < 3:
            return AllplanGeo.Vector2D(1, 0)

        p1 = points[1]
        p2 = points[2]

        second_dir = AllplanGeo.Vector2D(p2.X - p1.X, p2.Y - p1.Y)
        if second_dir.GetLength() < eps:
            p0 = points[0]
            second_dir = AllplanGeo.Vector2D(p2.X - p0.X, p2.Y - p0.Y)

        if second_dir.GetLength() < eps:
            return AllplanGeo.Vector2D(1, 0)

        second_dir.Normalize()
        return second_dir

    def create_swept_brep(self, pathpoints: list, use_preview: bool = False) -> tuple:
        """Create swept polyhedron from path points

        Args:
            pathpoints: List of points defining the path

        Returns:
            Tuple of (error_code, swept_polyhedron)
        """


        ref_point_id = self.build_ele.RefPointId.value
        start_offset = self.build_ele.Start_offset.value
        end_offset = self.build_ele.End_offset.value



        startpoint = pathpoints[0]

        pathpoints = self.prepare_path_points(pathpoints)

        if len(pathpoints) < 2:
            return (self._general_error_code(), None)

        eps = 1e-9

        normal_vector_start = self._find_first_valid_tangent(pathpoints)
        if normal_vector_start is None:
            return (self._general_error_code(), None)

        normal_vector_end = self.normal_vector_end(pathpoints)

        second_ortho_vector = self.second_ortho_vector(pathpoints)

        if abs(start_offset) > eps:
            if normal_vector_start.GetLength() < eps:
                return (self._general_error_code(), None)
            start_offset_vector = AllplanGeo.Vector3D(normal_vector_start.X, normal_vector_start.Y, normal_vector_start.Z)
            start_offset_vector.Normalize(-start_offset)
            offset_start_translation= AllplanGeo.Matrix3D()
            offset_start_translation.SetTranslation(start_offset_vector)
            offset_point = pathpoints[0]*offset_start_translation
            pathpoints[0]= offset_point
        startpoint = pathpoints[0]

        if abs(end_offset) > eps:
            if normal_vector_end is None or normal_vector_end.GetLength() < eps:
                return (self._general_error_code(), None)
            normal_vector_end.Normalize(end_offset)
            offset_end_translation= AllplanGeo.Matrix3D()
            offset_end_translation.SetTranslation(normal_vector_end)
            offset_point = pathpoints[-1]*offset_end_translation
            pathpoints[-1]= offset_point


        # Create and transform profile
        profile,preview_profile,reference_point,size_x,size_y = self.read_profile_symbol()

        # Use preview_profile (ref_rect) for preview to improve performance
        profile_to_use = [preview_profile] if use_preview else profile


        if ref_point_id == AllplanPalette.RefPointPosition.eCenterCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        else:
            offset_x = self.build_ele.Offset_X.value
            offset_y = self.build_ele.Offset_Y.value

        if self.build_ele.Mirror.value:
            offset_x = -offset_x
        normal_vector_start_after_offsets = self._find_first_valid_tangent(pathpoints)
        if normal_vector_start_after_offsets is None:
            # Keep original start tangent if start/end offsets collapsed the first segment.
            normal_vector_start_after_offsets = normal_vector_start

        transformed_profile = self.transform_profile(
            profile_to_use,
            normal_vector_start_after_offsets,
            second_ortho_vector,
            startpoint,
            offset_x,
            offset_y,
            -start_offset,
        )
        # Create profiles list

        # Create path from points
        polyline3d = AllplanGeo.Polyline3D(pathpoints)

        # convert profile to polylines and sweep as polyhedron
        profiles = self._to_polyline_list(transformed_profile)
        if len(profiles) == 0:
            return (self._general_error_code(), None)

        error_code, swept_poly = AllplanGeo.CreateSweptPolyhedron3D(
            profiles = profiles,
            path = polyline3d,
            closecaps = True,
            railrotation = True,
            rotAxis = AllplanGeo.Vector3D(0,0,1)
        )

        if error_code != AllplanGeo.eGeometryErrorCode.eOK:
            # Some environments are stricter with rail rotation on vertical-start rails.
            error_code, swept_poly = AllplanGeo.CreateSweptPolyhedron3D(
                profiles = profiles,
                path = polyline3d,
                closecaps = True,
                railrotation = False,
                rotAxis = AllplanGeo.Vector3D(0,0,1)
            )

        # transformed_preview_profile= self.transform_profile(preview_profile, normal_vector_start,second_ortho_vector, startpoint,offset_x,offset_y,-start_offset)

        # error_code, preview_brep = AllplanGeo.CreateSweptBRep3D(
        #     profiles = transformed_preview_profile,
        #     path = polyline3d,
        #     closecaps = True,
        #     railrotation = AllplanGeo.SweepRotationType.Unlocked
        # )

        return (error_code, swept_poly)

    def create_swept_brep_no_offset(self, pathpoints: list, use_preview: bool = False) -> tuple:
        """Create swept polyhedron from path points

        Args:
            pathpoints: List of points defining the path

        Returns:
            Tuple of (error_code, swept_polyhedron)
        """
        ref_point_id = self.build_ele.RefPointId.value

        pathpoints = self.prepare_path_points(pathpoints)

        if len(pathpoints) < 2:
            return (self._general_error_code(), None)

        normal_vector_start = self._find_first_valid_tangent(pathpoints)
        if normal_vector_start is None:
            return (self._general_error_code(), None)

        second_ortho_vector = self.second_ortho_vector(pathpoints)


        startpoint = pathpoints[0]

        # if self.build_ele.Closed_path.value or (pathpoints[0].X == pathpoints[-1].X and
        #     pathpoints[0].Y == pathpoints[-1].Y and
        #     pathpoints[0].Z == pathpoints[-1].Z):

        #     pathpoints.append(startpoint)



        # Create and transform profile
        profile,preview_profile,reference_point,size_x,size_y = self.read_profile_symbol()

        # Use preview_profile (ref_rect) for preview to improve performance
        profile_to_use = [preview_profile] if use_preview else profile

        if ref_point_id == AllplanPalette.RefPointPosition.eCenterCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        else:
            offset_x = self.build_ele.Offset_X.value
            offset_y = self.build_ele.Offset_Y.value

        if self.build_ele.Mirror.value:
            offset_x = -offset_x
        normal_vector_start = self._find_first_valid_tangent(pathpoints)
        if normal_vector_start is None:
            return (self._general_error_code(), None)
        start_offset = 0

        transformed_profile = self.transform_profile(profile_to_use, normal_vector_start,second_ortho_vector, startpoint,offset_x,offset_y,start_offset)


        # Create path from points
        polyline3d = AllplanGeo.Polyline3D(pathpoints)

        # Create swept polyhedron (converted from profile list first)
        profiles = self._to_polyline_list(transformed_profile)
        if len(profiles) == 0:
            return (self._general_error_code(), None)

        error_code, swept_poly = AllplanGeo.CreateSweptPolyhedron3D(
            profiles = profiles,
            path = polyline3d,
            closecaps = True,
            railrotation = True,
            rotAxis = AllplanGeo.Vector3D(0,0,1)
        )

        if error_code != AllplanGeo.eGeometryErrorCode.eOK:
            error_code, swept_poly = AllplanGeo.CreateSweptPolyhedron3D(
                profiles = profiles,
                path = polyline3d,
                closecaps = True,
                railrotation = False,
                rotAxis = AllplanGeo.Vector3D(0,0,1)
            )



        return (error_code, swept_poly)

    def calculate_cutplane_diff (self, angle) -> tuple:
        """Vypočítá rozdíl mezi referenčním bodem a rovinou"""
        _,_,reference_point,size_x,size_y = self.read_profile_symbol()
        ref_point_id = self.build_ele.RefPointId.value

        if ref_point_id == AllplanPalette.RefPointPosition.eCenterCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterLeft:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value-size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eCenterRight:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value+size_x/2
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value
        elif ref_point_id == AllplanPalette.RefPointPosition.eTopCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value-size_y/2
        elif ref_point_id == AllplanPalette.RefPointPosition.eBottomCenter:
            offset_x = -reference_point.X + self.build_ele.Offset_X.value
            offset_y = -reference_point.Y + self.build_ele.Offset_Y.value+size_y/2
        else:
            offset_x = self.build_ele.Offset_X.value
            offset_y = self.build_ele.Offset_Y.value
        # print(f"offset_x: {offset_x} ")


        distance_xl = math.tan(angle)*(size_x/2+reference_point.X+abs(offset_x))
        distance_xr = -math.tan(angle)*(size_x/2-reference_point.X+abs(offset_x))

        if self.build_ele.Mirror.value:
            distance_xl, distance_xr = -distance_xl, -distance_xr


        return distance_xl, distance_xr

    def calculate_path_length(self,pathpoints: list) -> float:
        """Vypočítá celkovou délku trasy z bodů polyline"""
        if len(pathpoints) < 2:
            return 0.0

        total_length = 0.0

        for i in range(len(pathpoints) - 1):
            point1 = pathpoints[i]
            point2 = pathpoints[i + 1]

            dx = point2.X - point1.X
            dy = point2.Y - point1.Y
            dz = point2.Z - point1.Z

            segment_length = (dx**2 + dy**2 + dz**2)**0.5
            total_length += segment_length
        start_offset = self.build_ele.Start_offset.value
        end_offset = self.build_ele.End_offset.value

        angle_start = math.radians(self.build_ele.Start_angle_horizontal.value)
        distance_xl_start, distance_xr_start = self.calculate_cutplane_diff(angle_start)

        angle_end = math.radians(self.build_ele.End_angle_horizontal.value)
        distance_xl_end, distance_xr_end = self.calculate_cutplane_diff(angle_end)

        distance_start = abs(min(distance_xl_start, distance_xr_start))
        distance_end = max(distance_xl_end, distance_xr_end)

        return total_length+start_offset+end_offset+distance_start+distance_end

    def resulting_geo(self, points) -> AllplanGeo.Polyhedron3D | None:
        """Compute the final polyhedron geometry for the given path.

        This function builds the central swept polyhedron and then optionally
        applies start/end trimming and unions depending on offsets and angles.
        The logic also respects the closed‑path and "show endpoints" settings
        to disable cuts when appropriate.

        Args:
            points: list of 3D points defining the path (local coordinates)

        Returns:
            resulting polyhedron or ``None`` on error
        """

        start_offset = self.build_ele.Start_offset.value
        angle_start = math.radians(self.build_ele.Start_angle_horizontal.value)
        end_offset = self.build_ele.End_offset.value
        angle_end = math.radians(self.build_ele.End_angle_horizontal.value)

        # ignore offsets/angles when path is closed (recompute within this method)
        is_closed = points and (points[0] == points[-1] or self.build_ele.Closed_path.value)
        if is_closed:
            start_offset = 0
            end_offset = 0
            angle_start = 0
            angle_end = 0

        points_global = points
        # if the ends have moved away, clear the flag that disables trims; the
        # previous subtraction failure was most likely due to near‑coincident
        # start/end locations.
        if self.cut_ends_disabled and self._ends_distance(points_global) > 1e-3:
            self.cut_ends_disabled = False

        error_code, swept_poly_middle = self.create_swept_brep(points_global)
        if error_code != AllplanGeo.eGeometryErrorCode.eOK:
            return None

        is_closed = points_global[0] == points_global[-1] or self.build_ele.Closed_path.value
        # if we already disabled cuts because of a previous subtraction failure we
        # simply return the middle sweep and behave as for a closed path.
        if (is_closed and start_offset == 0 and end_offset == 0) or self.cut_ends_disabled:
            if self.cut_ends_disabled:
                print(self.tr(1015, "Start/end cuts disabled due to subtraction error"))
            else:
                print(self.tr(1004, "Closed path with no offsets, skipping cuts"))
            return swept_poly_middle

        start_cut_plane, _ = self.start_cut_plane(points_global)
        end_cut_plane, _ = self.end_cut_plane(points_global)

        # --- start cut helper bodies ---------------------------------------
        above_poly_plus_start = None
        bellow_poly_minus_start = None
        # only trim start when a non‑zero angle is specified – planar cut at
        # 0° would produce identical geometry and later subtraction fails
        if angle_start != 0:
            normal_vector_start = self.normal_vector_start(points_global)
            normal_vector_start.Normalize(-start_offset)

            distance_x_l_start, distance_x_r_start = self.calculate_cutplane_diff(angle_start)
            normal_vector_start_minus = self.normal_vector_start(points_global)
            normal_vector_start_minus.Normalize(min(distance_x_r_start, distance_x_l_start, 1))
            offset_start_translation_minus = AllplanGeo.Matrix3D()
            offset_start_translation_minus.SetTranslation(normal_vector_start_minus)
            offset_start_translation_minus.Translate(normal_vector_start)

            normal_vector_start_plus = self.normal_vector_start(points_global)
            normal_vector_start_plus.Normalize(max(distance_x_r_start, distance_x_l_start, 1))
            offset_start_translation_plus = AllplanGeo.Matrix3D()
            offset_start_translation_plus.SetTranslation(normal_vector_start_plus)
            offset_start_translation_plus.Translate(normal_vector_start)

            point_global_minus_start = points_global[0] * offset_start_translation_minus
            point_global_plus_start = points_global[0] * offset_start_translation_plus
            points_global_start = [point_global_minus_start, point_global_plus_start]

            error_code, swept_poly_start_add = self.create_swept_brep_no_offset(points_global_start)
            _, above_poly_plus_start, bellow_poly_minus_start = AllplanGeo.CutPolyhedronWithPlane(
                swept_poly_start_add, start_cut_plane)
            if above_poly_plus_start is None or bellow_poly_minus_start is None:
                print(self.tr(1005, "CutPolyhedronWithPlane for start failed"))
                return None
        # ořez na konci
        above_poly_minus_end = None
        bellow_poly_plus_end = None
        if angle_end != 0:
            normal_vector_end = self.normal_vector_end(points_global)
            normal_vector_end.Normalize(end_offset)
            offset_end_translation = AllplanGeo.Matrix3D()
            offset_end_translation.SetTranslation(normal_vector_end)

            distance_x_l_end, distance_x_r_end = self.calculate_cutplane_diff(angle_end)

            normal_vector_end_minus = self.normal_vector_end(points_global)
            normal_vector_end_minus.Normalize(min(distance_x_l_end, distance_x_r_end,1))  # upravit v případě nulového úhlu
            offset_end_translation_minus = AllplanGeo.Matrix3D()
            offset_end_translation_minus.SetTranslation(normal_vector_end_minus)
            offset_end_translation_minus.Translate(normal_vector_end)

            normal_vector_end_plus = self.normal_vector_end(points_global)
            normal_vector_end_plus.Normalize(max(distance_x_l_end, distance_x_r_end,1))
            offset_end_translation_plus = AllplanGeo.Matrix3D()
            offset_end_translation_plus.SetTranslation(normal_vector_end_plus)
            offset_end_translation_plus.Translate(normal_vector_end)

            point_global_minus_end = points_global[-1] * offset_end_translation_minus
            point_global_plus_end = points_global[-1] * offset_end_translation_plus
            points_global_end = [point_global_minus_end, point_global_plus_end]

            error_code, swept_poly_end_add = self.create_swept_brep_no_offset(points_global_end)
            _, above_poly_minus_end, bellow_poly_plus_end = AllplanGeo.CutPolyhedronWithPlane(
                swept_poly_end_add, end_cut_plane)
            if above_poly_minus_end is None or bellow_poly_plus_end is None:
                print(self.tr(1006, "CutPolyhedronWithPlane for end failed"))
                return None

        resulting_geo = None

        if self.build_ele.Ladeni.value:
            result_poly = AllplanGeo.Polyhedron3DList()
            result_poly.append(swept_poly_middle)
            if bellow_poly_minus_start is not None:
                result_poly.append(bellow_poly_minus_start)
            if above_poly_minus_end is not None:
                result_poly.append(above_poly_minus_end)
            if above_poly_plus_start is not None:
                result_poly.append(above_poly_plus_start)
            if bellow_poly_plus_end is not None:
                result_poly.append(bellow_poly_plus_end)
            resulting_geo = result_poly
        else:
            if error_code == AllplanGeo.eGeometryErrorCode.eOK:
                temp = swept_poly_middle
                if bellow_poly_minus_start is not None:
                    err, temp2 = AllplanGeo.MakeSubtraction(temp, bellow_poly_minus_start)
                    if err == AllplanGeo.eGeometryErrorCode.eOK:
                        temp = temp2
                    else:
                        # subtraction failed; disable both end trims and behave like a
                        # closed path during subsequent creation/preview.
                        print(self.tr(1007, "MakeSubtraction failed: ") + str(err))
                        self.cut_ends_disabled = True
                        print(self.tr(1015, "Start/end cuts disabled due to subtraction error"))
                        return swept_poly_middle
                if above_poly_minus_end is not None:
                    err, temp2 = AllplanGeo.MakeSubtraction(temp, above_poly_minus_end)
                    if err == AllplanGeo.eGeometryErrorCode.eOK:
                        temp = temp2
                    else:
                        print(self.tr(1007, "MakeSubtraction failed: ") + str(err))
                        self.cut_ends_disabled = True
                        print(self.tr(1015, "Start/end cuts disabled due to subtraction error"))
                        return swept_poly_middle
                resulting_geo = temp

                # union back the trimmed pieces (skip None)
                poly_plus = AllplanGeo.Polyhedron3DList()
                if above_poly_plus_start is not None:
                    poly_plus.append(above_poly_plus_start)
                if bellow_poly_plus_end is not None:
                    poly_plus.append(bellow_poly_plus_end)
                poly_plus.append(resulting_geo)
                success, resulting_geo = AllplanGeo.MakeUnion(poly_plus)
                if not success:
                    print(self.tr(1008, "MakeUnion failed for polyhedron"))
                    return None
            else:
                print(self.tr(1014, "Initial create_swept_brep failed: ") + str(error_code))
                return None

        return resulting_geo

    def move_handle(self, handle_prop, input_pnt):
        """Called by the framework on every mouse move while dragging a handle.
        Sets a flag so execute() knows it is a live-drag preview call.
        """
        self._handle_dragging = True

        # Click handles for append/prepend must be handled here because
        # increment-button handle updates do not call modify_element_property.
        try:
            param_names = [param.param_prop_name for param in handle_prop.parameter_data]
        except Exception:
            param_names = []

        if "StartPathHandleClickCounter" in param_names:
            print("move_handle: StartPath handle clicked")
            self._handle_dragging = False
            self.on_control_event(self.build_ele.START_PATH)
            return None

        if "ContinuePathHandleClickCounter" in param_names:
            print("move_handle: ContinuePath handle clicked")
            self._handle_dragging = False
            self.on_control_event(self.build_ele.CONTINUE_PATH)
            return None

        raise NotImplementedError

    def on_preview_draw(self, polyline: AllplanGeo.Polyline3D) -> ModelEleList:
        """
        Preview během zadávání. Interactor posílá GLOBÁLNÍ polyline.
        Musíme ji zobrazit tak, jak je.
        """
        # Zde zatím nemáme finální placement matrix, takže vykreslujeme
        # geometrii přímo na globálních souřadnicích interactoru.
        model_ele_list = ModelEleList()

        points_global = polyline.Points

        # During live mouse move, refresh profile only once if cache is missing.
        if self.cached_profile_data is None:
            try:
                self.read_profile_symbol()
            except Exception:
                pass

        if self._append_mode and self._append_base_points_global:
            # merge base global with current preview points
            merged = self._merge_polylines(self._append_base_points_global, points_global)
            if len(merged) < 2:
                return ModelEleList()
            result = self.resulting_geo(merged)
            model_ele_list.append_geometry_3d(AllplanGeo.Polyline3D(merged))
            if result is not None:
                model_ele_list.append_geometry_3d(result)
            return model_ele_list
        if self._prepend_mode and self._prepend_base_points_global:
            # merge current preview points BEFORE base global
            # Reverse the order of new input points so each newly clicked point
            # becomes the new first point (prepended before previous new points).
            reversed_new = list(reversed(points_global)) if points_global is not None else []
            merged = self._merge_polylines(reversed_new, self._prepend_base_points_global)
            if len(merged) < 2:
                return ModelEleList()
            result = self.resulting_geo(merged)
            model_ele_list.append_geometry_3d(AllplanGeo.Polyline3D(merged))
            if result is not None:
                model_ele_list.append_geometry_3d(result)
            return model_ele_list

        if len(points_global) < 2:
            return ModelEleList()

        # Zde musíme volat create_swept_brep s GLOBÁLNÍMI body,
        # protože chceme vidět výsledek pod myší.
        result = self.resulting_geo(points_global)

        model_ele_list.append_geometry_3d(polyline)
        if result is not None:
            model_ele_list.append_geometry_3d(result)

        return model_ele_list

    def execute(self) -> CreateElementResult:
        """
        Vytvoření elementu.
        """
        model_ele_list = ModelEleList()

        # Pracujeme s LOKÁLNÍMI body
        points_local = self.build_ele.PolylinePoints_local.value
        startpoint = self.build_ele.ReferencePoint.value

        # every time the element is (re)created we reset the cut‑disable flag
        # so recover from previous geometry errors if the user modifies the path
        # or parameters.
        self.cut_ends_disabled = False


        if not points_local or len(points_local) < 2:
            # Still generate the profile picture even without path points
            try:
                self.read_profile_symbol()
            except Exception:
                pass
            if not self._initial_preview_refreshed and getattr(self, 'palette_service', None) is not None:
                self.palette_service.update_palette(-1, False)
                self._initial_preview_refreshed = True
            return CreateElementResult()

        trim_rules_changed = self._apply_closed_path_trim_rules(points_local)
        if trim_rules_changed and getattr(self, 'palette_service', None) is not None:
            self.palette_service.update_palette(-1, False)

        # 1. PLACEMENT MATRIX (To nejdůležitější pro fixaci polohy)
        # Zjistíme, kde objekt ve světě leží.
        placement_mat = AllplanGeo.Matrix3D()


        if self.is_modification_mode:
            # KLÍČOVÝ BOD: Pokud uživatel objekt posunul (funkcí Move),
            # get_insert_matrix() nám vrátí novou polohu.
            # Tím zajistíme, že objekt neskočí zpět na původní místo.
            placement_mat = self.build_ele.get_insert_matrix()


        elif hasattr(self, 'first_run_start_point'):
            # První vložení - vytvoříme matici z bodu kliknutí
            sp = self.first_run_start_point
            placement_mat.SetTranslation(AllplanGeo.Vector3D(sp.X, sp.Y, sp.Z))
        if self.is_modification_mode:
            # Never force placement in modification mode; keep insert matrix placement only.
            self._forced_placement_point = None
            startpoint = startpoint*placement_mat
        elif self._forced_placement_point is not None:
            startpoint = self._forced_placement_point
            try:
                print(f"execute: using forced placement point ({startpoint.X:.6f},{startpoint.Y:.6f},{startpoint.Z:.6f})")
            except Exception:
                pass
            self._forced_placement_point = None
        else:
            startpoint = startpoint*placement_mat

        # 2. GEOMETRIE (Vždy lokální)

        if len(points_local) >= 2:
            # verify geometry can be created (result is thrown away, final
            # geometry is produced by :meth:`resulting_geo` later)
            error_code, _ = self.create_swept_brep(points_local)

        if error_code != AllplanGeo.eGeometryErrorCode.eOK:
            return CreateElementResult()

        display_pathpoints = self.prepare_path_points(points_local)
        path_polyline = AllplanGeo.Polyline3D(display_pathpoints)

        # closed path? either explicit flag or first==last
        is_closed_path = False
        if display_pathpoints:
            is_closed_path = (
                self.build_ele.Closed_path.value or
                (display_pathpoints[0] == display_pathpoints[-1])
            )
        # read toggle checkbox value (controlled by handle)
        show_endpoints = bool(self.build_ele.ShowEndpointHandles.value)
        # disable offset handles if path closed, we are showing endpoint handles,
        # or the error flag has been raised by a failed subtraction.
        disable_offset_handles = is_closed_path or show_endpoints or self.cut_ends_disabled

        texture_def = AllplanBasisEle.TextureDefinition(self.build_ele.Surface.value)

        # model_ele_list = ModelEleList()
        # model_ele_list.append_geometry_3d(swept_brep)

        com_prop_path = AllplanBaseElements.CommonProperties()
        com_prop_path.Color = 5
        com_prop_path.HelpConstruction = True


        model_ele_list.append_geometry_3d(path_polyline, com_prop_path)
        # outline is handled separately with PythonPartUtil (see later in execute)

        # 3. HANDLES (Lokální)
        # PointListHandlesCreator vytváří handles na souřadnicích, které mu dáme.
        # Dáme mu LOKÁLNÍ body.
        # Allplan tyto handles automaticky transformuje maticí 'placement_mat',
        # kterou vracíme na konci funkce. Takže ve viewportu budou sedět na objektu.

        handle_list = HandleList()

        # determine lists separately for point handles and segment-center handles
        pts_for_segment_handles = points_local  # always use full list so mid handles remain

        if not show_endpoints and len(points_local) > 2:
            # Interior points only – must loop manually to preserve correct list_index.
            # PointListHandlesCreator.point_list always enumerates from 0 regardless of
            # which slice is passed, causing an off-by-one error when the first point is
            # hidden (handle at points_local[1] would receive list_index=0 and modify
            # points_local[0] instead of points_local[1]).
            for i in range(1, len(points_local) - 1):
                info_text = Template(self.tr(1010, "Point $index, Shift to delete")).substitute(index=i)
                HandleCreator.point(handle_list, "PolylinePoints_local",
                                    AllplanGeo.Point3D(points_local[i]),
                                    i, info_text, True)
        else:
            PointListHandlesCreator.point_list(
                handle_list = handle_list,
                name = "PolylinePoints_local",
                handle_points = points_local,
                info_text_template = Template(self.tr(1010, "Point $index, Shift to delete")),
                delete_point = True
            )

        PointListHandlesCreator.point_list_segment_center(
            handle_list = handle_list,
            name = "PolylinePoints_local",
            handle_points = pts_for_segment_handles,
            info_text_template = Template(self.tr(1011, "Insert point")),
            index_offset = 1
        )

        # Handle pro Start_offset a endoffset - posunutí začátku a konce podél normály k trase
        # shown only when offsets are zero (see later) and we are not in endpoint mode
        if len(points_local) > 1 and not disable_offset_handles:
            normal_vector_start = self.normal_vector_start(points_local)
            normal_vector_length = normal_vector_start.GetLength()

            if normal_vector_length > 0:
                normal_vector_start.Normalize()

                # Vypočítáme bod ve směru normal_vector
                offset_vector = AllplanGeo.Vector3D(
                    normal_vector_start.X * self.build_ele.Start_offset.value,
                    normal_vector_start.Y * self.build_ele.Start_offset.value,
                    normal_vector_start.Z * self.build_ele.Start_offset.value
                )

                start_offset_ref_point = points_local[0]

                offset_handle_point = start_offset_ref_point - offset_vector

                HandleCreator.vector_distance(
                    handle_list = handle_list,
                    dir_name = "Start_offset",
                    handle_point = offset_handle_point,
                    ref_point = start_offset_ref_point,
                    dir_vector = normal_vector_start.Reverse(),
                    info_text = self.tr(1012, "Start offset")
                )

            normal_vector_end = self.normal_vector_end(points_local)
            normal_vector_length = normal_vector_end.GetLength()

            if normal_vector_length > 0:
                normal_vector_end.Normalize()

                # Vypočítáme bod ve směru normal_vector
                offset_vector = AllplanGeo.Vector3D(
                    normal_vector_end.X * self.build_ele.End_offset.value,
                    normal_vector_end.Y * self.build_ele.End_offset.value,
                    normal_vector_end.Z * self.build_ele.End_offset.value
                )


                offset_handle_point = points_local[-1] + offset_vector

                HandleCreator.vector_distance(
                    handle_list = handle_list,
                    dir_name = "End_offset",
                    handle_point = offset_handle_point,
                    ref_point = points_local[-1],
                    dir_vector = normal_vector_end,
                    info_text = self.tr(1013, "End offset")
                )

        if not disable_offset_handles:
            eps = 1e-9
            normal_vector_start.Reverse()
            rotation_vector = AllplanGeo.Vector3D(0, 0, -1)
            fallback_dir = self.second_ortho_vector(points_local)
            if fallback_dir is None or fallback_dir.GetLength() < eps:
                fallback_dir = AllplanGeo.Vector2D(1, 0)

            plane_vector_start = normal_vector_start.To2D
            ortho_plane_vector_start = AllplanGeo.Vector2D(plane_vector_start)
            ortho_plane_vector_start.Orthogonal()
            if ortho_plane_vector_start.GetLength() < eps:
                ortho_plane_vector_start = AllplanGeo.Vector2D(fallback_dir)
            _,cut_line3d_start = self.start_cut_plane(points_local)


            HandleCreator.angle(handle_list, "Start_angle_horizontal", cut_line3d_start.GetEndPoint(), cut_line3d_start.GetStartPoint() ,
                            AllplanGeo.AxisPlacement3D(cut_line3d_start.GetStartPoint(),ortho_plane_vector_start.To3D,
                                                        rotation_vector),
                            info_text = self.tr(1003, "Z rotation handle"))

            plane_vector_end = normal_vector_end.To2D
            ortho_plane_vector_end = AllplanGeo.Vector2D(plane_vector_end)
            ortho_plane_vector_end.Orthogonal()
            if ortho_plane_vector_end.GetLength() < eps:
                ortho_plane_vector_end = AllplanGeo.Vector2D(fallback_dir)
            _,cut_line3d_end = self.end_cut_plane(points_local)

            HandleCreator.angle(handle_list, "End_angle_horizontal", cut_line3d_end.GetEndPoint(), cut_line3d_end.GetStartPoint() ,
                            AllplanGeo.AxisPlacement3D(cut_line3d_end.GetStartPoint(),ortho_plane_vector_end.To3D,
                                                        rotation_vector),
                            info_text = self.tr(1003, "Z rotation handle"))

        # add toggle handles whenever the path is open – user must always be
        # able to switch to endpoint-handle mode regardless of offset values
        if not is_closed_path:
            # action handles for prepend/append, shifted 100 mm along tangents
            if len(points_local) >= 2:
                p0 = points_local[0]
                p1 = points_local[1]
                t0 = AllplanGeo.Vector3D(p1.X - p0.X, p1.Y - p0.Y, p1.Z - p0.Z)
                if t0.GetLength() > 0:
                    t0.Normalize(-100)
                    handle_prepend = p0 + t0
                    HandleCreator.increment(
                        handle_list,
                        "StartPathHandleClickCounter",
                        handle_prepend,
                        1,
                        info_text=self.tr(1101, "Přidat před začátek")
                    )

            if len(points_local) >= 2:
                q0 = points_local[-2]
                q1 = points_local[-1]
                t1 = AllplanGeo.Vector3D(q1.X - q0.X, q1.Y - q0.Y, q1.Z - q0.Z)
                if t1.GetLength() > 0:
                    t1.Normalize(100)
                    handle_append = q1 + t1
                    HandleCreator.increment(
                        handle_list,
                        "ContinuePathHandleClickCounter",
                        handle_append,
                        1,
                        info_text=self.tr(1100, "Pokračovat v trase")
                    )

            # compute perpendicular offset for start and end
            if len(points_local) >= 2:
                p0 = points_local[0]
                p1 = points_local[1]
                v = AllplanGeo.Vector3D(p1.X - p0.X, p1.Y - p0.Y, p1.Z - p0.Z)
                perp = AllplanGeo.Vector3D(-v.Y, v.X, 0)
                if perp.GetLength() != 0:
                    perp.Normalize(100)
                handle_start = p0 + perp
                HandleCreator.checkbox(
                    handle_list,
                    "ShowEndpointHandles",
                    handle_start,
                    self.build_ele.ShowEndpointHandles.value,
                    info_text_checked=self.tr(1001, "Hide endpoint handles"),
                    info_text_uncheck=self.tr(1002, "Show endpoint handles")
                )
            if len(points_local) >= 2:
                q0 = points_local[-2]
                q1 = points_local[-1]
                w = AllplanGeo.Vector3D(q1.X - q0.X, q1.Y - q0.Y, q1.Z - q0.Z)
                perp2 = AllplanGeo.Vector3D(-w.Y, w.X, 0)
                if perp2.GetLength() != 0:
                    perp2.Normalize(100)
                handle_end = q1 + perp2
                HandleCreator.checkbox(
                    handle_list,
                    "ShowEndpointHandles",
                    handle_end,
                    self.build_ele.ShowEndpointHandles.value,
                    info_text_checked=self.tr(1001, "Hide endpoint handles"),
                    info_text_uncheck=self.tr(1002, "Show endpoint handles")
                )

        result = self.resulting_geo(points_local)


        if result is not None:
            pyp_util = PythonPartUtil()
            pyp_util.add_pythonpart_view_3d(AllplanBasisEle.ModelElement3D(self.com_prop, texture_def, result))

            # compute 2D outline by hidden calculus
            # skip during live handle dragging (every mouse-move frame) for performance;
            # during dragging show the 3D solid as a temporary 2D substitute;
            # generate the proper outline on first placement and on final commit.
            is_dragging = self._handle_dragging
            self._handle_dragging = False  # reset so next (non-drag) execute() includes the outline
            if self.is_modification_mode and is_dragging:
                pyp_util.add_pythonpart_view_2d(AllplanBasisEle.ModelElement3D(self.com_prop, texture_def, result))
            else:
                outline = self.create_plan_outline(points_local)
                if outline is not None:
                    pyp_util.add_pythonpart_view_2d(outline)

        else:
            print(self.tr(1009, "Warning: resulting_geo returned None, no geometry created"))
            return CreateElementResult()

        pyp_util.add_pythonpart_view_2d3d(model_ele_list)


        length = self.calculate_path_length(display_pathpoints) / 1000
        attribute_list = BuildingElementAttributeList()
        attribute_list.add_attribute(220, length)
        profile_name = self.filename if self.filename is not None else ""
        attribute_list.add_attribute(507, profile_name)
        # store PNG path (prefer cached PNG name, then ProfilePicture.value)
        png_path = getattr(self, 'cached_png_name', None) or getattr(getattr(self.build_ele, 'ProfilePicture', None), 'value', None) or ""
        attribute_list.add_attribute(72, png_path)
        # attribute_list.add_attributes(AllplanArchEle.ProfileCatalogService.GetProfileAttributes(self.build_ele.SymbolName.value, self.doc))

        pyp_util.add_attribute_list(attribute_list)

        pythonpart = pyp_util.create_pythonpart(
            self.build_ele
        )


        if self.is_modification_mode:
            return CreateElementResult(elements = pythonpart, handles = handle_list)
        if hasattr(self, 'first_run_start_point'):
            return CreateElementResult(elements = pythonpart, handles = handle_list,placement_point=startpoint)

        return CreateElementResult(elements = pythonpart, handles = handle_list)
