import pytest
import numpy as np
from astropy import units as u
from astropy.time import Time
from glue.core import Data
from numpy.testing import assert_allclose

from jdaviz.core.line_layers import ComputedVerticalLineLayerArtist


@pytest.mark.parametrize('helper_name', ['helper', 'deconfigged_helper'])
def test_reset_limits(helper_name, light_curve_like_kepler_quarter, request):
    helper = request.getfixturevalue(helper_name)
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    tv = helper.viewers['flux-vs-time']._obj.glue_viewer

    orig_xlims = (tv.state.x_min, tv.state.x_max)
    orig_ylims = (tv.state.y_min, tv.state.y_max)
    # set xmin and ymin to midpoints
    new_xmin = (tv.state.x_min + tv.state.x_max) / 2
    new_ymin = (tv.state.y_min + tv.state.y_max) / 2
    tv.state.x_min = new_xmin
    tv.state.y_min = new_ymin

    tv.state._reset_x_limits()
    assert tv.state.x_min == orig_xlims[0]
    assert tv.state.y_min == new_ymin

    tv.state._reset_y_limits()
    assert tv.state.y_min == orig_ylims[0]


@pytest.mark.parametrize('helper_name', ['helper', 'deconfigged_helper'])
def test_observation_time_layers(helper_name, light_curve_like_kepler_quarter, request):
    helper = request.getfixturevalue(helper_name)
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    app = helper._app
    reference = viewer.data()[0].meta['reference_time']
    original_y = viewer.state.y_min, viewer.state.y_max

    image = Data(label='image', image=np.ones((3, 4)))
    image.meta['_jdaviz_observation_time'] = reference + 120 * u.d
    spectrum = Data(label='spectrum', flux=np.ones(10))
    spectrum.meta['_jdaviz_observation_time'] = (reference + 15 * u.d).tdb
    app.add_data(image)
    app.add_data(spectrum)
    assert image.label in viewer.data_menu._obj.dataset.choices
    viewer.data_menu.add_data(image.label, spectrum.label)

    artists = [artist for artist in viewer.layers
               if isinstance(artist, ComputedVerticalLineLayerArtist)]
    assert len(artists) == 2
    for artist, expected in zip(artists, [120, 15]):
        assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)], [expected, expected])
    assert len(viewer.data()) == 1
    assert_allclose([viewer.state.y_min, viewer.state.y_max], original_y)
    assert viewer.state.x_max >= 120
    options = app.get_tray_item_from_name('g-plot-options')
    options.viewer.selected = viewer.reference
    options.plugin_opened = True
    options.layer.selected = image.label
    options.line_width.value = 4
    assert artists[0].state.linewidth == 4
    assert artists[0].line_mark.stroke_width == 4
    coords = helper.plugins['Markers']._obj.coords_info
    coords._viewer_mouse_event(viewer, {'event': 'mousemove', 'domain': {'x': 0, 'y': 0}})
    assert coords.as_dict()['data_label'] != image.label
    viewer.data_menu.set_layer_visibility(image.label, False)
    viewer.state.reset_limits()
    assert viewer.state.x_max < 120
    viewer.data_menu.set_layer_visibility(image.label, True)

    app.rename_data('image', 'renamed image')
    assert artists[0].layer.label == 'renamed image'
    app.data_item_remove('renamed image')
    assert artists[0] not in viewer.layers
    assert artists[1] in viewer.layers
    viewer.data_menu.layer.selected = [spectrum.label]
    viewer.data_menu.remove_from_viewer()
    spectrum.meta['_jdaviz_observation_time'] = reference + 25 * u.d
    viewer.data_menu.add_data(spectrum.label)
    artist = next(artist for artist in viewer.layers if artist.layer is spectrum)
    assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)], [25, 25])


def test_observation_time_menu_filter(deconfigged_helper, light_curve_like_kepler_quarter):
    helper = deconfigged_helper
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    app = helper._app
    reference = viewer.data()[0].meta['reference_time']
    image = Data(label='image', image=np.ones((2, 2)))
    spectrum = Data(label='spectrum', flux=np.ones(2))
    missing = Data(label='missing', image=np.ones((2, 2)))
    unset = Data(label='unset', image=np.ones((2, 2)))
    image.meta['_jdaviz_observation_time'] = reference + 10 * u.d
    spectrum.meta['_jdaviz_observation_time'] = reference + 20 * u.d
    unset.meta['_jdaviz_observation_time'] = None
    app.add_data(image)
    app.add_data(spectrum)
    app.add_data(missing)
    app.add_data(unset)
    menu = viewer.data_menu
    assert image.label in menu.data_labels_unloaded
    assert spectrum.label in menu.data_labels_unloaded
    assert missing.label not in menu.data_labels_unloaded
    assert unset.label not in menu.data_labels_unloaded
    menu.add_data(spectrum.label)
    artist = next(layer for layer in viewer.layers if layer.layer is spectrum)
    assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)], [20, 20])


def test_observation_time_invalid(deconfigged_helper, light_curve_like_kepler_quarter):
    helper = deconfigged_helper
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    invalid = Data(label='invalid observation', image=np.ones((2, 2)))
    invalid.meta['_jdaviz_observation_time'] = '2020-01-01'
    helper._app.add_data(invalid)
    with pytest.raises(ValueError, match='finite scalar astropy Time'):
        viewer.add_data(invalid)
    assert not any(artist.layer is invalid for artist in viewer.layers)
    invalid.meta['_jdaviz_observation_time'] = Time(['2020-01-01', '2020-01-02'])
    with pytest.raises(ValueError, match='finite scalar astropy Time'):
        viewer.add_data(invalid)
    phase = helper.plugins['Ephemeris'].create_phase_viewer()._obj.glue_viewer
    with pytest.raises(ValueError, match='finite scalar astropy Time'):
        phase.add_data(invalid)


@pytest.mark.parametrize('helper_name', ['helper', 'deconfigged_helper'])
def test_observation_time_phase_layers(helper_name, light_curve_like_kepler_quarter, request):
    helper = request.getfixturevalue(helper_name)
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    time_viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    curve = time_viewer.state.layers[0].layer
    reference = curve.meta['reference_time']
    image = Data(label='image', image=np.ones((2, 2)))
    image.meta['_jdaviz_observation_time'] = (reference + 10.25 * u.d).tdb
    spectrum = Data(label='spectrum', flux=np.ones(2))
    spectrum.meta['_jdaviz_observation_time'] = reference + 11.5 * u.d
    missing = Data(label='missing', image=np.ones((2, 2)))
    for data in (image, spectrum, missing):
        helper._app.add_data(data)
    time_viewer.data_menu.add_data(image.label)

    ephem = helper.plugins['Ephemeris']
    ephem.update_ephemeris(period=4, t0=0.25, wrap_at=0.5)
    phase = ephem._obj.default_phase_viewer
    assert missing.label not in phase.data_menu.data_labels_unloaded
    assert image.label in phase.data_menu.data_labels_loaded
    assert spectrum.label in phase.data_menu.data_labels_unloaded
    phase.data_menu.add_data(spectrum.label)
    image_artist = next(layer for layer in phase.layers if layer.layer is image)
    spectrum_artist = next(layer for layer in phase.layers if layer.layer is spectrum)

    def assert_position(artist, expected):
        assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)],
                        [expected, expected], atol=1e-6)

    assert_position(image_artist, -0.5)
    assert_position(spectrum_artist, -0.1875)
    helper.plugins['Time Selector'].value = 10.25
    assert_allclose(phase.slice_indicator.value, -0.5)

    ephem.add_component('other')
    ephem.update_ephemeris(period=3, t0=0.5, wrap_at=1)
    other = ephem.create_phase_viewer()._obj.glue_viewer
    other_artist = next(layer for layer in other.layers if layer.layer is image)
    assert_position(other_artist, 0.25)
    assert_position(image_artist, -0.5)
    clone = other.clone_viewer()._obj.glue_viewer
    clone_artist = next(layer for layer in clone.layers if layer.layer is image)
    assert_position(clone_artist, 0.25)

    ephem.update_ephemeris(ephem_component='default', period=3, t0=0.5,
                           dpdt=0.001, wrap_at=1)
    expected = (np.log(1 + 0.001 / 3 * (10.25 - 0.5)) / 0.001) % 1
    assert_position(image_artist, expected)
    assert_position(other_artist, 0.25)
    assert_position(clone_artist, 0.25)

    ephem.update_ephemeris(period=4)
    assert_position(image_artist, expected)
    assert_position(other_artist, 0.4375)
    assert_position(clone_artist, 0.4375)

    helper._app.remove_data_from_viewer(phase.reference, curve.label)
    assert not np.isfinite(image_artist.line_mark.x).any()
    helper._app.add_data_to_viewer(phase.reference, curve.label)
    assert_position(image_artist, expected)


def test_observation_time_reference_removed_and_restored(deconfigged_helper,
                                                         light_curve_like_kepler_quarter):
    helper = deconfigged_helper
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    curve = next(layer.layer for layer in viewer.layers
                 if not isinstance(layer, ComputedVerticalLineLayerArtist))
    data = Data(label='image', image=np.ones((2, 2)))
    data.meta['_jdaviz_observation_time'] = viewer.data()[0].meta['reference_time'] + 10 * u.d
    helper._app.add_data(data)
    viewer.data_menu.add_data(data.label)
    artist = next(layer for layer in viewer.layers if layer.layer is data)

    helper._app.remove_data_from_viewer(viewer.reference, curve.label)
    assert not np.isfinite(artist.line_mark.x).any()
    helper._app.add_data_to_viewer(viewer.reference, curve.label)
    assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)], [10, 10])


def test_observation_time_on_loaded_spectrum(deconfigged_helper, light_curve_like_kepler_quarter):
    from astropy.nddata import NDData
    from astropy.wcs import WCS
    from specutils import Spectrum

    helper = deconfigged_helper
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')
    viewer = helper.viewers['flux-vs-time']._obj.glue_viewer
    reference = viewer.data()[0].meta['reference_time']
    spectrum = Spectrum(flux=np.ones(4) * u.Jy, spectral_axis=np.arange(1, 5) * u.um)
    helper.load(spectrum, format='1D Spectrum', data_label='observation')
    data = helper._app.data_collection['observation']
    data.meta['_jdaviz_observation_time'] = reference + 20 * u.d
    helper._app.add_data_to_viewer(viewer.reference, data.label)
    artist = next(artist for artist in viewer.layers if artist.layer is data)
    assert isinstance(artist, ComputedVerticalLineLayerArtist)
    assert_allclose(artist.line_mark.x[np.isfinite(artist.line_mark.x)], [20, 20])
    assert len(viewer.data()) == 1

    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ['RA---TAN', 'DEC--TAN']
    helper.load(NDData(np.ones((4, 4)), wcs=wcs, unit=u.Jy),
                format='Image', data_label='observation image')
    image = helper._app.data_collection['observation image[DATA]']
    image.meta['_jdaviz_observation_time'] = reference + 30 * u.d
    helper._app.add_data_to_viewer(viewer.reference, image.label)
    image_artist = next(artist for artist in viewer.layers if artist.layer is image)
    assert isinstance(image_artist, ComputedVerticalLineLayerArtist)
    assert_allclose(image_artist.line_mark.x[np.isfinite(image_artist.line_mark.x)], [30, 30])


@pytest.mark.remote_data
@pytest.mark.parametrize('helper_name', ['helper', 'deconfigged_helper'])
def test_clone(helper_name, light_curve_like_kepler_quarter, request):
    helper = request.getfixturevalue(helper_name)
    helper.load(light_curve_like_kepler_quarter, format='Light Curve')

    def_viewer = helper.viewers['flux-vs-time']
    assert helper._get_clone_viewer_reference(def_viewer._obj.reference) == 'flux-vs-time[1]'

    new_viewer = def_viewer._obj.glue_viewer.clone_viewer()
    assert helper._get_clone_viewer_reference(new_viewer._obj.reference) == 'flux-vs-time[2]'

    # TODO: replace with test fixture
    from lightkurve import search_targetpixelfile
    tpf = search_targetpixelfile("KIC 001429092",
                                 mission="Kepler",
                                 cadence="long",
                                 quarter=10).download()
    helper.load(tpf)
    im_viewer = helper.viewers['TPF']
    assert helper._get_clone_viewer_reference(im_viewer._obj.reference) == 'TPF[1]'
    im_viewer._obj.glue_viewer.clone_viewer()
