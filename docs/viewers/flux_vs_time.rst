.. _lcviz-viewer-time:

************
Flux vs Time
************

Display flux as a function of time for one or more light curves.

Overview
========

The Flux vs Time viewer (registry name ``lcviz-time-viewer``) is lcviz's primary viewer for
exploring light curve data. It displays flux (or any chosen flux column) on the y-axis against
time on the x-axis, with full support for zooming, panning, subset selection, and
slice indicators for linked TPF cube views.

Multiple light curves can be overlaid in the same viewer.  Additional Flux vs Time viewers
can be created via the Viewer Creator controls in jdaviz.

UI Access
=========

.. guidestar-demo:: _static/jdaviz-wireframe.html
   :js: jdaviz-wireframe-actions.js
   :css: jdaviz-wireframe.css
   :repeat: false
   :steps-json: [{"action": "show-sidebar", "value": "loaders", "delay": 1500, "caption": "Open the data loader"}, {"action": "select-tab", "value": "Viewer", "delay": 1500, "caption": "Select the Viewer tab"}, {"action": "select-dropdown", "value": "Viewer Type:Flux vs Time", "delay": 1500, "caption": "Set viewer type to Flux vs Time"}]

API Access
==========

.. code-block:: python

    import jdaviz as jd
    import lcviz
    from lightkurve import search_lightcurve

    lc = search_lightcurve("HAT-P-11", mission="Kepler",
                           cadence="long", quarter=10).download()
    jd.load(lc, format="Light Curve")
    jd.show()

    # Access the time viewer
    tv = jd.viewers['flux-vs-time[1]']
    tv.state.x_min  # current x axis minimum

Observation times
=================

An image or spectrum can be shown as a vertical line by setting its data-collection
metadata ``_jdaviz_observation_time`` to a finite scalar `~astropy.time.Time`.
The value should represent the observation midpoint. The loaders do not populate
this metadata automatically yet.

For example, after loading a light curve and an image labeled ``my image``::

    from astropy.time import Time

    image = jd._app.data_collection['my image']
    image.meta['_jdaviz_observation_time'] = Time('2020-01-01T12:00:00', scale='utc')
    jd._app.add_data_to_viewer(tv._obj.reference, image.label)

The line is tied to the original dataset and can be styled, hidden, and removed
through the viewer's data menu. Metadata assigned before a dataset is added to
the data collection also makes it available in that menu. Editing metadata on
an already loaded dataset does not notify the menu or refresh a displayed line;
remove and re-add the layer to use the new time.

Times are displayed relative to the light curve's reference time. Astropy handles
time-scale conversion, but does not automatically make observatory times
barycentric: the supplied time and light curve must use compatible reference
locations. In a :ref:`phase viewer <lcviz-viewer-phase>`, the same observation
time is folded using that viewer's ephemeris and updates when the ephemeris changes.

Glue currently renders line positions as 32-bit floats, so time precision decreases
with distance from the reference time (about five seconds at 1,000 days).

.. seealso::

    :class:`~lcviz.viewers.TimeScatterView`
        API documentation for the Flux vs Time viewer.
