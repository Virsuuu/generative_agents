from django.test import RequestFactory, SimpleTestCase
from unittest.mock import patch, mock_open
import json

from .views import update_environment, persona_sprite_assets, simulation_time_at_step


class SimulationViewTests(SimpleTestCase):
    def test_completed_time_is_frame_time_plus_step_duration(self):
        movement = {"persona": {}, "meta": {"curr_time": "February 13, 2023, 23:59:55"}}
        meta = {"step": 7, "curr_time": "February 14, 2023, 00:01:05", "sec_per_step": 10}
        request = RequestFactory().post(
            "/update_environment/", {"sim_code": "fixture", "step": 0},
            content_type="application/json",
        )
        with patch("translator.views.check_if_file_exists", return_value=True), patch(
            "translator.views.open", side_effect=[
                mock_open(read_data=json.dumps(movement)).return_value,
                mock_open(read_data=json.dumps(meta)).return_value,
            ],
        ):
            frame = json.loads(update_environment(request).content)
        self.assertEqual(frame["<step>"], 0)
        self.assertEqual(frame["meta"]["curr_time"], "February 13, 2023, 23:59:55")
        self.assertEqual(frame["meta"]["completed_time"], "February 14, 2023, 00:00:05")

    def test_waiting_response_does_not_read_metadata(self):
        request = RequestFactory().post(
            "/update_environment/", {"sim_code": "fixture", "step": 1},
            content_type="application/json",
        )
        with patch("translator.views.check_if_file_exists", return_value=False), patch(
            "translator.views.open"
        ) as read:
            self.assertEqual(json.loads(update_environment(request).content), {"<step>": -1})
        read.assert_not_called()

    def test_saved_step_clock_matches_checkpoint(self):
        meta = {"step": 1, "curr_time": "February 13, 2023, 00:00:10", "sec_per_step": 10}
        with patch("translator.views.open", mock_open(read_data=json.dumps(meta))):
            self.assertEqual(simulation_time_at_step("fixture", 0), "February 13, 2023, 00:00:00")
            self.assertEqual(simulation_time_at_step("fixture", 1), meta["curr_time"])

    def test_original_sprites_are_available_and_unknown_persona_uses_client_fallback(self):
        names = ["Isabella Rodriguez", "Maria Lopez", "Klaus Mueller"]
        assets = persona_sprite_assets([(name, name.replace(" ", "_")) for name in names]
                                      + [("Unknown Agent", "Unknown_Agent")])
        self.assertEqual([name for name, _ in assets], names)
        self.assertEqual(len({url for _, url in assets}), 3)
