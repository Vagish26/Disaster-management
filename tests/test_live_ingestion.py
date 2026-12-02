import pytest
import json
from src.config import PROCESSED_DATA_DIR
from src.data_ingestion.mock_sensor_feed import MockSensorFeedAdapter
from src.data_ingestion.weather_adapter import OpenMeteoWeatherAdapter
from src.data_ingestion.live_ingestion_service import LiveIngestionService

@pytest.fixture
def network():
    net_path = PROCESSED_DATA_DIR / "chennai_city_network.json"
    with open(net_path, "r", encoding="utf-8") as f:
        return json.load(f)

def test_mock_sensor_feed_polling():
    adapter = MockSensorFeedAdapter()
    telemetry = adapter.poll_telemetry_at_time(600.0)
    assert "node_sensors" in telemetry
    assert "edge_sensors" in telemetry

def test_weather_adapter_fallback():
    adapter = OpenMeteoWeatherAdapter()
    weather = adapter.fetch_current_weather(13.04, 80.20)
    assert "rainfall_rate_mm_h" in weather
    assert "timestamp" in weather

def test_live_ingestion_service_tick(network):
    service = LiveIngestionService(network=network)
    callback_called = []

    def mock_listener(updates):
        callback_called.append(updates)

    service.register_recomputation_listener(mock_listener)
    res = service.trigger_scheduled_ingestion_tick(advance_time_by_s=600.0)

    assert res["tick"] == 1
    assert res["sim_time_s"] == 600.0
    assert "updated_edge_count" in res

