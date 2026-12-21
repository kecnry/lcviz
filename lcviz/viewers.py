import numpy as np

from glue.core.subset import Subset
from glue.config import data_translator
from glue.core import BaseData
from glue.core.exceptions import IncompatibleAttribute
from glue.core.roi import RangeROI
from glue.core.subset_group import GroupedSubset
from glue.viewers.common.line_layers import LineLayerState

from glue_jupyter.bqplot.scatter import BqplotScatterView
from glue_jupyter.bqplot.common.line_layers import BqplotVerticalLineLayerArtist

from astropy import units as u
from astropy.time import Time

from jdaviz.core.registries import viewer_registry
from jdaviz.core.line_layers import add_vertical_line_layer
from jdaviz.configs.cubeviz.plugins.viewers import (CubevizImageView,
                                                    WithSliceIndicator, WithSliceSelection)
from jdaviz.configs.default.plugins.viewers import JdavizViewerMixin
from jdaviz.configs.specviz.plugins.viewers import Spectrum1DViewer
from jdaviz.utils import get_subset_type

from lcviz.state import ScatterViewerState
from lcviz.events import EphemerisChangedMessage
from lcviz.utils import is_lc, is_tpf

from lightkurve import LightCurve

__all__ = ['TimeScatterView', 'PhaseScatterView', 'CubeView']


class ComputedVerticalLineLayerArtist(BqplotVerticalLineLayerArtist):
    """Vertical lines using the viewer's computed x positions."""

    def compute_line_positions(self):
        positions = np.asarray(self.view.line_layer_positions(self.layer)).ravel()
        return np.unique(positions[np.isfinite(positions)])


@viewer_registry("lcviz-time-viewer", label="flux-vs-time")
class TimeScatterView(JdavizViewerMixin, WithSliceIndicator, BqplotScatterView):
    _slice_tool_label = 'time'

    # categories: zoom resets, zoom, pan, subset, select tools, shortcuts
    tools_nested = [
                    ['jdaviz:homezoom', 'jdaviz:prevzoom'],
                    ['jdaviz:boxzoom', 'jdaviz:xrangezoom', 'jdaviz:yrangezoom'],
                    ['jdaviz:panzoom', 'jdaviz:panzoom_x', 'jdaviz:panzoom_y'],
                    ['bqplot:xrange', 'bqplot:yrange', 'bqplot:rectangle'],
                    ['jdaviz:selectslice'],
                    ['jdaviz:viewer_focus_toggle', 'jdaviz:viewer_clone',
                     'jdaviz:viewer_popout']
                ]
    default_class = LightCurve
    _state_cls = ScatterViewerState

    _native_mark_classnames = ('Image', 'ImageGL', 'Scatter', 'ScatterGL', 'Lines')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.display_mask = False
        self.time_unit = kwargs.get('time_unit', u.d)
        self.initialize_toolbar(default_tool_priority=['jdaviz:selectslice'])
        self._subscribe_to_layers_update()
        # hack to inherit a small subset of methods from Spectrum1DViewer
        # TODO: refactor jdaviz so these can be included in some mixin
        self._show_uncertainty_changed = lambda value: Spectrum1DViewer._show_uncertainty_changed(self, value)  # noqa
        self._plot_uncertainties = lambda: Spectrum1DViewer._plot_uncertainties(self)
        # TODO: _plot_uncertainties in specviz is hardcoded to look at spectral_axis and so crashes
        self._clean_error = lambda: Spectrum1DViewer._clean_error(self)
        self.density_map = kwargs.get('density_map', False)

        self.state._line_layer_positions = self.line_layer_positions
        self.state.add_callback('layers', self._refresh_observation_lines)
        self.data_menu._obj.dataset.add_filter(self._is_supported_data)

    def _is_supported_data(self, data):
        return is_lc(data) or data.meta.get('_jdaviz_observation_time') is not None

    def line_layer_positions(self, layer):
        if isinstance(layer, Subset):
            return []
        time = layer.meta['_jdaviz_observation_time']
        for state in self.state.layers:
            data = state.layer
            if isinstance(data, BaseData) and is_lc(data):
                reference_time = data.meta['reference_time']
                unit = u.Unit(data.get_component('dt').units)
                return [(time - reference_time).to_value(unit)]
        return []

    def _refresh_observation_lines(self, *args):
        for artist in self.layers:
            if isinstance(artist, ComputedVerticalLineLayerArtist):
                artist.update()

    @property
    def slice_component_label(self):
        # label of the component in the lightcurves corresponding to the slice axis
        # calling data_collection_item.get_component(slice_component_label) must work
        return 'dt'

    @property
    def slice_display_unit_name(self):
        return 'time'

    def _set_slice_indicator_value(self, value):
        # Override to ensure visibility for 1D light curves.
        # The parent class SliceIndicatorMarks._set_visibility checks for 3D data,
        # which hides the indicator for 1D light curves.
        self.slice_indicator.value = value
        if len(self.layers) > 0:
            self.slice_indicator.visible = True
            self.slice_indicator.label.visible = self.slice_indicator._show_value

    def data(self, cls=None):
        data = []

        # TODO: generalize upstream in jdaviz.
        # This method is generalized from
        # jdaviz/configs/specviz/plugins/viewers.py
        # to support non-spectral viewers.
        for layer_state in self.state.layers:
            if isinstance(layer_state, LineLayerState):
                continue
            if hasattr(layer_state, 'layer'):
                lyr = layer_state.layer
                # For raw data, just include the data itself
                if isinstance(lyr, BaseData):
                    _class = cls or self.default_class

                    if _class is not None:
                        cache_key = lyr.label
                        if cache_key in self.jdaviz_app._get_object_cache:
                            layer_data = self.jdaviz_app._get_object_cache[cache_key]
                        else:
                            layer_data = lyr.get_object(cls=_class)
                            self.jdaviz_app._get_object_cache[cache_key] = layer_data

                        data.append(layer_data)

                # For subsets, make sure to apply the subset mask to the layer data first
                elif isinstance(lyr, (Subset, GroupedSubset)):
                    layer_data = lyr

                    if _class is not None:
                        handler, _ = data_translator.get_handler_for(_class)
                        try:
                            layer_data = handler.to_object(layer_data)
                        except IncompatibleAttribute:
                            continue
                    data.append(layer_data)

        return data

    def _apply_layer_defaults(self, layer_state):
        if isinstance(layer_state, LineLayerState):
            return
        if getattr(layer_state.layer, 'meta', {}).get('Plugin', None) == 'Binning':
            # increased size of binned results, by default
            layer_state.size = 5
        layer_state.points_mode = 'markers'

    def set_plot_axes(self):
        # set which components should be plotted
        dc = [dci for dci in self.jdaviz_app.data_collection
              if is_lc(dci) and 'dt' in [str(c) for c in dci.components]]
        if not len(dc):
            return
        component_labels = [comp.label for comp in dc[0].components]

        # Get data to be used for axes labels
        light_curves = self.data()
        if not light_curves:
            return
        light_curve = light_curves[0]
        self._set_plot_x_axes(dc, component_labels, light_curve)
        self._set_plot_y_axes(dc, component_labels, light_curve)

    def _set_plot_x_axes(self, dc, component_labels, light_curve=None, reference_time=None):
        self.state.x_att = dc[0].components[component_labels.index('dt')]

        x_unit = self.time_unit

        if light_curve is not None and reference_time is None:
            reference_time = light_curve.meta.get('reference_time', None)
        elif reference_time is None:
            reference_time = dc[0].coords.reference_time

        xlabel = f'{str(x_unit.physical_type).title()} from {reference_time.iso} ({x_unit})'

        self.figure.axes[0].label = xlabel
        self.figure.axes[0].num_ticks = 5

    def _set_plot_y_axes(self, dc, component_labels, light_curve):
        self.state.y_att = dc[0].components[component_labels.index('flux')]

        y_unit = light_curve.flux.unit
        y_unit_physical_type = str(y_unit.physical_type).title()

        common_count_rate_units = (u.electron / u.s, u.dn / u.s, u.ct / u.s)

        if y_unit_physical_type == 'Unknown':
            if y_unit.is_equivalent(common_count_rate_units):
                y_unit_physical_type = 'Flux'
        if y_unit_physical_type == 'Dimensionless':
            y_unit_physical_type = 'Relative Flux'

        ylabel = f'{y_unit_physical_type}'

        if not y_unit.is_equivalent(u.dimensionless_unscaled):
            ylabel += f' ({y_unit})'

        self.figure.axes[1].label = ylabel

        # Make it so y axis label is not covering tick numbers (sometimes)
        self.figure.axes[1].label_offset = "-50"

        # Set (X,Y)-axis to scientific notation if necessary:
        self.figure.axes[0].tick_format = 'g'
        self.figure.axes[1].tick_format = 'g'

        self.figure.axes[1].num_ticks = 5

    def _expected_subset_layer_default(self, layer_state):
        if isinstance(layer_state, LineLayerState):
            return
        if get_subset_type(layer_state.layer) == 'spatial':
            # do not show spatial subsets in time or phase viewers
            layer_state.visible = False
        else:
            layer_state.linewidth = 3

            # optionally prevent subset from being rendered
            # as a density map, rather than shaded markers over data:
            layer_state.density_map = self.density_map

    def add_data(self, data, color=None, alpha=None, **layer_state):
        """
        Overrides the base class to handle subset styling defaults.

        Parameters
        ----------
        data : :class:`glue.core.data.Data`
            Data object with the light curve.
        color : obj
            Color value for plotting.
        alpha : float
            Alpha value for plotting.

        Returns
        -------
        result : bool
            `True` if successful, `False` otherwise.
        """
        if not is_lc(data) and '_jdaviz_observation_time' in data.meta:
            time = data.meta['_jdaviz_observation_time']
            if not isinstance(time, Time) or not time.isscalar or not np.isfinite(time.jd):
                raise ValueError("_jdaviz_observation_time must be a finite scalar astropy Time")
            if data in self._layer_artist_container:
                return True
            add_vertical_line_layer(self, data, color=color, alpha=alpha,
                                    artist_cls=ComputedVerticalLineLayerArtist, **layer_state)
            self.state.reset_limits()
            return True

        result = super().add_data(data, color, alpha, **layer_state)

        for layer in self.layers:
            # optionally render as a density map
            if not isinstance(layer.state, LineLayerState):
                layer.state.density_map = self.density_map

        # Set default linewidth on any created subset layers
        for layer in self.state.layers:
            if "Subset" in layer.layer.label and layer.layer.data.label == data.label:
                layer.linewidth = 3

        # update viewer limits when data are added
        self.set_plot_axes()
        self.state.reset_limits()

        return result

    def _show_uncertainty_changed(*args, **kwargs):
        # method required by jdaviz
        pass

    def apply_roi(self, roi, use_current=False):
        if isinstance(roi, RangeROI):
            # allow ROIs describing times to be applied with min and max defined as:
            #  1. floats, representing bounds in units of ``self.time_unit``
            #  2. Time objects, which get converted to work like (1) via the reference time
            if isinstance(roi.min, Time) or isinstance(roi.max, Time):
                reference_time = self.data()[0].meta.get('reference_time', 0)
                roi = roi.transformed(xfunc=lambda x: (x - reference_time).to_value(self.time_unit))

        super().apply_roi(roi, use_current=use_current)


@viewer_registry("lcviz-phase-viewer", label="flux-vs-phase")
class PhaseScatterView(TimeScatterView):
    _slice_tool_label = 'phase'
    _clone_attrs = ('_ephemeris_component',)

    def __init__(self, *args, **kwargs):
        self._ephemeris_component = 'default'
        super().__init__(*args, **kwargs)
        self.session.hub.subscribe(self, EphemerisChangedMessage,
                                   handler=self._on_ephemeris_changed)

    def line_layer_positions(self, layer):
        times = super().line_layer_positions(layer)
        return [self.times_to_phases(times[0])] if times else []

    def _on_ephemeris_changed(self, msg):
        if msg.ephemeris_label == self._ephemeris_component:
            self._refresh_observation_lines()

    def clone_viewer(self):
        clone = super().clone_viewer()
        clone._obj.glue_viewer._refresh_observation_lines()
        return clone

    @property
    def ephemeris(self):
        ephem = self.jdaviz_helper.plugins.get('Ephemeris', None)
        if ephem is None:
            raise ValueError("must have ephemeris plugin loaded to access ephemeris")
        return ephem.ephemerides.get(self._ephemeris_component)

    def _set_plot_x_axes(self, dc, component_labels, light_curve):
        # setting of y_att will be handled by ephemeris plugin
        # only consider light-curve data; TPF/cube data has a 'dt' component
        # but no phase component, so filtering here avoids a ValueError when
        # a TPF is the first entry in the data collection.
        lc_dc = [dci for dci in dc if is_lc(dci)]
        if not lc_dc:
            return
        lc_component_labels = [comp.label for comp in lc_dc[0].components]
        phase_lbl = f'phase:{self._ephemeris_component}'
        if phase_lbl not in lc_component_labels:
            return
        self.state.x_att = lc_dc[0].components[lc_component_labels.index(phase_lbl)]
        self.figure.axes[0].label = 'phase'
        self.figure.axes[0].num_ticks = 5

    def times_to_phases(self, times):
        ephem = self.jdaviz_helper.plugins.get('Ephemeris', None)
        if ephem is None:
            raise ValueError("must have ephemeris plugin loaded to convert")

        return ephem.times_to_phases(times, ephem_component=self._ephemeris_component)

    def _set_slice_indicator_value(self, value):
        # NOTE: on first call, this will initialize the indicator itself
        self.slice_indicator.value = self.times_to_phases(value)


@viewer_registry("lcviz-cube-viewer", label="cube")
class CubeView(CubevizImageView, WithSliceSelection):
    # categories: zoom resets, zoom, pan, subset, select tools, shortcuts
    tools_nested = [
                    ['jdaviz:homezoom', 'jdaviz:prevzoom'],
                    ['jdaviz:boxzoom'],
                    ['jdaviz:panzoom'],
                    ['bqplot:rectangle'],
                    ['jdaviz:viewer_focus_toggle', 'jdaviz:viewer_clone',
                     'jdaviz:viewer_popout']
                ]
    # TODO: can we vary this default_class based on Kepler vs TESS, etc?
    # see https://github.com/spacetelescope/lcviz/pull/81#discussion_r1469721009
    default_class = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.display_mask = False
        self.time_unit = kwargs.get('time_unit', u.d)
        self.initialize_toolbar()
        self._subscribe_to_layers_update()

        # Hide axes by default
        self.state.show_axes = False

        # TODO: refactor upstream so lcviz can inherit cubeviewer methods/setup without
        # jdaviz-specific logic:
        # * _default_spectrum_viewer_reference_name
        # * _default_flux_viewer_reference_name
        # * _default_uncert_viewer_reference_name

        def data_not_in_viewer(data):
            return data.label not in self.data_menu.layer.choices

        self.data_menu._obj.dataset.filters = ['is_not_wcs_only',
                                               data_not_in_viewer,
                                               is_tpf]

    @property
    def slice_component_label(self):
        # label of the component in the cubes corresponding to the slice axis
        # calling data_collection_item.get_component(slice_component_label) on any
        # input cube-data must work
        return 'dt'

    @property
    def slice_index(self):
        # index in viewer.slices corresponding to the slice axis
        return 0

    @property
    def slice_display_unit_name(self):
        return 'time'

    def _initial_x_axis(self, *args):
        # Make sure that the x_att/y_att is correct on data load
        # called via a callback set upstream in CubevizImageView when reference_data is changed
        ref_data = self.state.reference_data
        if ref_data is not None:
            self.state.x_att = ref_data.id['Pixel Axis 2 [x]']
            self.state.y_att = ref_data.id['Pixel Axis 1 [y]']

    def _on_layers_update(self, layers=None):
        super()._on_layers_update(layers=layers)
        ref_data = self.state.reference_data
        if ref_data is None:
            return
        flux_comp = ref_data.id['flux']
        for layer in self.state.layers:
            if hasattr(layer, 'attribute') and layer.attribute != flux_comp:
                layer.attribute = flux_comp

    def _expected_subset_layer_default(self, layer_state):
        # NOTE: spectral here means xrange (i.e. not spatial)
        if get_subset_type(layer_state.layer) == 'spectral':
            # ONLY show spatial subsets in image/cube viewer
            return False

    def data(self, cls=None):
        # TODO: generalize upstream in jdaviz.
        # This method is generalized from
        # jdaviz/configs/cubeviz/plugins/viewers.py
        return [layer_state.layer
                for layer_state in self.state.layers
                if hasattr(layer_state, 'layer') and
                isinstance(layer_state.layer, BaseData)]
