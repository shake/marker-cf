"""Download Marker model artifacts while building the container image."""

from marker.models import create_model_dict


if __name__ == "__main__":
    models = create_model_dict()
    print(f"Preloaded {len(models)} Marker model artifacts")

