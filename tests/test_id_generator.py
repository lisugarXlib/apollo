from src.utils import id_generator


def test_generate_car_id_normalizes_components():
    lower = id_generator.generate_car_id("model", "hry64", "2024", "red", "white stripes", "hw exotics")
    noisy = id_generator.generate_car_id(" MODEL ", " HRY64 ", "2024", "  Red  ", "White   Stripes", "HW EXOTICS")
    assert lower == noisy


def test_generate_model_id_normalizes_url():
    canonical = id_generator.generate_model_id("https://hotwheels.fandom.com/wiki/Datsun_240Z")
    noisy = id_generator.generate_model_id("HTTPS://HOTWHEELS.FANDOM.COM/wiki/Datsun_240Z/?utm_source=x#section")
    encoded = id_generator.generate_model_id("https://hotwheels.fandom.com/wiki/Datsun%20240Z")

    assert canonical == noisy
    assert encoded != ""
