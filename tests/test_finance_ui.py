from src import finance_ui as ui

LABELS = list("abcdefgh")


class TestAxisCap:
    def test_no_cap_without_an_outlier(self):
        assert ui.axis_cap([100, 110, 120, 130, 140, 150, 160]) is None

    def test_caps_at_three_times_the_75th_percentile(self):
        assert ui.axis_cap([100] * 8 + [5000]) == 300

    def test_too_few_values_are_never_capped(self):
        assert ui.axis_cap([1, 2, 1000]) is None

    def test_zeros_and_negatives_do_not_count(self):
        assert ui.axis_cap([0, 0, 0, -5, 100, 100, 100]) is None


class TestStackedBars:
    def test_an_outlier_bar_is_cut_off_and_labelled(self):
        svg = ui.stacked_bars_svg(
            LABELS, {"x": [100, 120, 90, 110, 130, 100, 9000, 105]}, ["#f00"]
        )
        assert "scale capped at $" in svg
        assert "▲ $9,000" in svg

    def test_the_top_of_the_axis_is_the_cap_not_the_outlier(self):
        svg = ui.stacked_bars_svg(
            LABELS, {"x": [100, 120, 90, 110, 130, 100, 9000, 105]}, ["#f00"]
        )
        assert ">$9,000<" not in svg  # only the "▲ $9,000" marker mentions it

    def test_no_outlier_is_drawn_as_before(self):
        svg = ui.stacked_bars_svg(
            LABELS, {"x": [100, 120, 90, 110, 130, 100, 140, 105]}, ["#f00"]
        )
        assert "capped" not in svg and "▲" not in svg

    def test_a_line_past_the_cap_stays_on_the_chart(self):
        svg = ui.stacked_bars_svg(
            LABELS,
            {"x": [100, 120, 90, 110, 130, 100, 140, 105]},
            ["#f00"],
            line=[100, 120, 90, 110, 130, 100, 140, 9000],
        )
        assert "scale capped" in svg
        ys = [
            float(p.split(",")[1])
            for p in svg.split('<polyline points="')[1].split('"')[0].split()
        ]
        assert min(ys) >= 20  # the top margin: nothing drawn above the plot


class TestLines:
    def test_an_outlier_point_is_ringed_and_labelled(self):
        svg = ui.lines_svg(
            LABELS,
            {"a": [1, 2, 3, 2, 1, 2, 3, 900], "b": [1] * 8},
            ["#f00", "#0f0"],
        )
        assert "scale capped" in svg
        assert 'r="6"' in svg and ">$900<" in svg

    def test_no_outlier_is_drawn_as_before(self):
        svg = ui.lines_svg(LABELS, {"a": [1, 2, 3, 2, 1, 2, 3, 2]}, ["#f00"])
        assert "capped" not in svg and 'r="6"' not in svg


def test_lines_svg_skips_months_without_data():
    svg = ui.lines_svg(["a", "b", "c"], {"x": [1.0, None, float("nan")]}, ["#f00"])
    assert svg.count("<circle") == 1
