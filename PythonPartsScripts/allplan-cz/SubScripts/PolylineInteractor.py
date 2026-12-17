""" implementation of the interactor for the polyline input """

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import NemAll_Python_AllplanSettings as AllplanSettings
import NemAll_Python_BaseElements as AllplanBaseEle
import NemAll_Python_BasisElements as AllplanBasisEle
import NemAll_Python_Geometry as AllplanGeo
import NemAll_Python_IFW_Input as AllplanIFW

from TypeCollections.ModelEleList import ModelEleList

from ScriptObjectInteractors.BaseScriptObjectInteractor import BaseScriptObjectInteractor
from ScriptObjectInteractors.OnCancelFunctionResult import OnCancelFunctionResult



@dataclass
class PolylineInteractorResult:
    """ implementation of the polyline input result
    """

    input_polyline : AllplanGeo.Polyline3D = AllplanGeo.Polyline3D()
    """Input polyline"""


class PolylineInteractor(BaseScriptObjectInteractor):
    """ implementation of the interactor for the polyline input
    """

    def __init__(self,
                 interactor_result  : PolylineInteractorResult,
                 common_prop        : AllplanBaseEle.CommonProperties = AllplanSettings.AllplanGlobalSettings.GetCurrentCommonProperties(),
                 z_coord_input      : bool = True,
                 allow_single_point : bool = False,
                 single_point_anchor: (AllplanGeo.Point3D | None) = None,
                 preview_function   : (Callable[[AllplanGeo.Polyline3D], ModelEleList] | None)  = None):
        """ Create the interactor

        Args:
            interactor_result:   result of the interactor
            common_prop:         common properties for the polyline preview
            z_coord_input:       allow input of a 3d polyline
            multi_polyline_input: multi polyline input
            preview_function:    function for generating preview elements during the input
        """

        super().__init__()

        self.interactor_result   = interactor_result
        self.common_prop         = common_prop
        self.z_coord_input       = z_coord_input
        self.allow_single_point  = allow_single_point
        self.single_point_anchor = single_point_anchor
        self.preview_function    = preview_function
        self.polyline_input       = None
        self._last_clicked_point3d = None
        self._last_nonempty_preview_polyline = AllplanGeo.Polyline3D()
        self._last_committed_polyline = AllplanGeo.Polyline3D()
        self._last_preview_count = 0


    def start_input(self,
                    coord_input: AllplanIFW.CoordinateInput):
        """ start the input

        Args:
            coord_input: API object for the coordinate input, element selection, ... in the Allplan view
        """

        super().start_input(coord_input)

        self.polyline_input = AllplanIFW.PolylineInput(coord_input, self.z_coord_input)
        self._last_clicked_point3d = None
        self._last_nonempty_preview_polyline = AllplanGeo.Polyline3D()
        self._last_committed_polyline = AllplanGeo.Polyline3D()
        self._last_preview_count = 0

        coord_input.StartScriptObjectInteractor()


    def on_cancel_function(self) -> OnCancelFunctionResult:
        """ Handles the cancel function event (triggered e.g. by hitting ESC, ...)

        Returns:
            True/False for success.
        """

        if self.polyline_input:
            result_polyline = self.polyline_input.GetPolyline()
            result_count = self._point_count(result_polyline)
            result_valid = result_polyline.IsValid()
            print(f"[PolylineInteractor] on_cancel: allow_single_point={self.allow_single_point}, get_polyline_count={result_count}, get_polyline_valid={result_valid}")

            # For single-point mode, final GetPolyline may still be invalid/empty
            # while GetPreviewPolyline keeps the currently entered point.
            if self.allow_single_point and not result_polyline.IsValid():
                try:
                    preview_polyline = self.polyline_input.GetPreviewPolyline()
                    preview_count = self._point_count(preview_polyline)
                    preview_valid = preview_polyline.IsValid()
                    print(f"[PolylineInteractor] on_cancel: preview_count={preview_count}, preview_valid={preview_valid}")
                    # Prefer the exact point captured on click, because preview may reflect
                    # the current cursor when ESC is pressed a second time.
                    if self._point_count(self._last_committed_polyline) >= 1:
                        print("[PolylineInteractor] on_cancel: using committed polyline snapshot as fallback")
                        result_polyline = self._clone_polyline(self._last_committed_polyline)
                    elif self._last_clicked_point3d is not None:
                        print("[PolylineInteractor] on_cancel: using captured clicked point as fallback")
                        pf = AllplanGeo.Polyline3D()
                        try:
                            pf += self._last_clicked_point3d
                            result_polyline = pf
                        except Exception:
                            result_polyline = preview_polyline
                    elif self._point_count(self._last_nonempty_preview_polyline) >= 1:
                        print("[PolylineInteractor] on_cancel: using stored non-empty preview snapshot as fallback")
                        result_polyline = self._clone_polyline(self._last_nonempty_preview_polyline)
                    elif preview_count >= 1:
                        print("[PolylineInteractor] on_cancel: using preview polyline as fallback")
                        result_polyline = preview_polyline
                except Exception:
                    print("[PolylineInteractor] on_cancel: preview fallback failed")
                    pass

                # Optional workaround: convert single clicked point to a two-point
                # polyline [anchor, clicked_point] to keep downstream behavior
                # consistent with normal (>=2) polyline input.
                if self.single_point_anchor is not None and self._point_count(result_polyline) == 1:
                    try:
                        pt = result_polyline.Points[0]
                        two_point = AllplanGeo.Polyline3D()
                        two_point += self.single_point_anchor
                        two_point += pt
                        result_polyline = two_point
                        print("[PolylineInteractor] on_cancel: expanded single-point input to anchor+click")
                    except Exception:
                        pass

            self.interactor_result.input_polyline = result_polyline
            self.polyline_input = None

        is_valid = self.interactor_result.input_polyline.IsValid()
        if not is_valid and self.allow_single_point:
            single_point_ok = self._point_count(self.interactor_result.input_polyline) >= 1
            print(f"[PolylineInteractor] on_cancel: single_point_ok={single_point_ok}")
            is_valid = single_point_ok

        final_count = self._point_count(self.interactor_result.input_polyline)
        print(f"[PolylineInteractor] on_cancel: final_count={final_count}, return={'CONTINUE_INPUT' if is_valid else 'CANCEL_INPUT'}")

        # Reset captured click after handling cancel
        self._last_clicked_point3d = None
        self._last_nonempty_preview_polyline = AllplanGeo.Polyline3D()
        self._last_committed_polyline = AllplanGeo.Polyline3D()
        self._last_preview_count = 0

        return OnCancelFunctionResult.CONTINUE_INPUT if is_valid else OnCancelFunctionResult.CANCEL_INPUT

    @staticmethod
    def _point_count(polyline: AllplanGeo.Polyline3D) -> int:
        """Return robust point count for API objects that may not expose pythonic len()."""
        if polyline is None:
            return 0

        try:
            return int(polyline.Count())
        except Exception:
            pass

        try:
            return len(polyline.Points)
        except Exception:
            return 0

    @staticmethod
    def _clone_polyline(polyline: AllplanGeo.Polyline3D) -> AllplanGeo.Polyline3D:
        """Clone polyline by copying points to a new instance."""
        cloned = AllplanGeo.Polyline3D()
        if polyline is None:
            return cloned

        try:
            for p in polyline.Points:
                cloned += p
        except Exception:
            pass

        return cloned

    def on_preview_draw(self):
        """ Handles the preview draw event
        """

        if self.polyline_input:
            preview_polyline = self.polyline_input.GetPreviewPolyline()

            self.draw_preview(preview_polyline)


    def on_mouse_leave(self):
        """ Handles the mouse leave event
        """

        if self.polyline_input:
            self.draw_preview(self.polyline_input.GetPolyline())


    def process_mouse_msg(self,
                          mouse_msg: int,
                          pnt      : AllplanGeo.Point2D,
                          msg_info : Any) -> bool:
        """ Process the mouse message event

        Args:
            mouse_msg: mouse message ID
            pnt:       input point in Allplan view coordinates
            msg_info:  additional mouse message info

        Returns:
            True/False for success.
        """

        if not self.polyline_input:
            return False

        self.polyline_input.ExecuteInput(mouse_msg, pnt, msg_info)

        # Keep a stable snapshot of the last non-empty preview to avoid using
        # current cursor position after additional ESC presses.
        try:
            preview_after_click = self.polyline_input.GetPreviewPolyline()
            preview_count = self._point_count(preview_after_click)

            if preview_count >= 1 and self._point_count(self._last_nonempty_preview_polyline) == 0:
                self._last_nonempty_preview_polyline = self._clone_polyline(preview_after_click)
                print(f"[PolylineInteractor] process_mouse_msg: stored first non-empty preview, mouse_msg={mouse_msg}, count={preview_count}")

            # Capture only on left-button down (WM_LBUTTONDOWN == 513), and use
            # committed polyline (GetPolyline), not preview, to avoid cursor/rubberband points.
            if mouse_msg == 513:
                committed = self.polyline_input.GetPolyline()
                committed_count = self._point_count(committed)
                if committed_count >= 1:
                    self._last_committed_polyline = self._clone_polyline(committed)
                    try:
                        idx = int(committed.Count()) - 1
                        self._last_clicked_point3d = committed.Points[idx]
                    except Exception:
                        try:
                            self._last_clicked_point3d = committed.Points[-1]
                        except Exception:
                            self._last_clicked_point3d = None
                    print(f"[PolylineInteractor] process_mouse_msg: captured committed click, count={committed_count}")

            if preview_count != self._last_preview_count:
                print(f"[PolylineInteractor] process_mouse_msg: mouse_msg={mouse_msg}, preview_count={preview_count}, prev_preview_count={self._last_preview_count}")
                self._last_preview_count = preview_count
        except Exception:
            pass

        self.draw_preview(self.polyline_input.GetPreviewPolyline())

        return True


    def draw_preview(self, polyline: AllplanGeo.Polyline3D):
        """ draw the preview

        Args:
            polyline: polyline
        """

        if not self.polyline_input:
            return

        preview_elements = [AllplanBasisEle.ModelElement3D(self.common_prop, polyline)] if self.preview_function is None else \
                            self.preview_function(polyline)

        AllplanBaseEle.DrawElementPreview(self.polyline_input.GetInputViewDocument(),
                                          AllplanGeo.Matrix3D(), preview_elements, True, None)

    def __del__(self):
        """ destructor
        """

        if self.polyline_input:
            self.polyline_input = None