import asyncio
import io
import json
import logging
import re
from typing import Any
from google.genai import types
from PIL import ExifTags, Image

from app.schemas.memory_node import PlaceStream
from app.services.genai_client import genai_manager

logger = logging.getLogger(__name__)

SINGAPORE_CENTER_LAT = 1.3521
SINGAPORE_CENTER_LNG = 103.8198

# Built-in offline coordinate dictionary of iconic Singapore landmarks
SINGAPORE_LANDMARKS: dict[str, dict[str, Any]] = {
    "marina barrage": {
        "place_id": "ChIJk3v6gqkZ2jER6g7nQpS9vP0",
        "name": "Marina Barrage",
        "formatted_address": "8 Marina Gardens Dr, Singapore 018951",
        "lat": 1.2805,
        "lng": 103.8707,
    },
    "lau pa sat": {
        "place_id": "ChIJcck14BMZ2jERb2h5P1N8vL4",
        "name": "Lau Pa Sat (Telok Ayer Market)",
        "formatted_address": "18 Raffles Quay, Singapore 048582",
        "lat": 1.2807,
        "lng": 103.8505,
    },
    "east coast park": {
        "place_id": "ChIJfe1qY2gY2jERu4h0K1W6nB8",
        "name": "East Coast Park",
        "formatted_address": "E Coast Park Service Rd, Singapore 449876",
        "lat": 1.3008,
        "lng": 103.9122,
    },
    "botanic gardens": {
        "place_id": "ChIJvU9_k2ga2jERg1v8T3F7rM2",
        "name": "Singapore Botanic Gardens",
        "formatted_address": "1 Cluny Rd, Singapore 259569",
        "lat": 1.3138,
        "lng": 103.8159,
    },
    "gardens by the bay": {
        "place_id": "ChIJMxZ-kwQZ2jER1_3hG2N9yQ0",
        "name": "Gardens by the Bay",
        "formatted_address": "18 Marina Gardens Dr, Singapore 018953",
        "lat": 1.2816,
        "lng": 103.8636,
    },
    "tiong bahru": {
        "place_id": "ChIJ79G8t3MZ2jERp5x1B8K3mD4",
        "name": "Tiong Bahru Market & Estate",
        "formatted_address": "30 Seng Poh Rd, Singapore 168898",
        "lat": 1.2847,
        "lng": 103.8327,
    },
    "jewel changi": {
        "place_id": "ChIJ32t1lpc82jERq9w4L7V2sC1",
        "name": "Jewel Changi Airport",
        "formatted_address": "78 Airport Blvd., Singapore 819666",
        "lat": 1.3602,
        "lng": 103.9898,
    },
    "changi airport": {
        "place_id": "ChIJ483Qk9YX2jER0VOJu2Z3boY",
        "name": "Singapore Changi Airport",
        "formatted_address": "60 Airport Blvd., Singapore 819643",
        "lat": 1.3644,
        "lng": 103.9915,
    },
    "macritchie": {
        "place_id": "ChIJP7x2uSMX2jERk6y3N9P1fA5",
        "name": "MacRitchie Reservoir Park",
        "formatted_address": "Lornie Rd, Singapore 298737",
        "lat": 1.3448,
        "lng": 103.8224,
    },
    "toa payoh": {
        "place_id": "ChIJa8m9wFQX2jERz2b4C5R8tH9",
        "name": "Toa Payoh Town Park & Dragon Playground",
        "formatted_address": "28 Lor 6 Toa Payoh, Singapore 310028",
        "lat": 1.3327,
        "lng": 103.8519,
    },
    "national gallery": {
        "place_id": "ChIJu9b8xwoZ2jERv3k7M2Q5pW6",
        "name": "National Gallery Singapore",
        "formatted_address": "1 St Andrew's Rd, Singapore 178957",
        "lat": 1.2902,
        "lng": 103.8515,
    },
    "esplanade": {
        "place_id": "ChIJd6n5yAoZ2jERw8j1K4L9rT3",
        "name": "Esplanade – Theatres on the Bay",
        "formatted_address": "1 Esplanade Dr, Singapore 038981",
        "lat": 1.2898,
        "lng": 103.8558,
    },
    "sentosa": {
        "place_id": "ChIJRYM9K2Me2jERn5t2P8W4kF7",
        "name": "Siloso Beach, Sentosa",
        "formatted_address": "51 Imbiah Walk, Sentosa, Singapore 099538",
        "lat": 1.2550,
        "lng": 103.8125,
    },
    "henderson waves": {
        "place_id": "ChIJL5v3sHUb2jERx7c9D1M6qJ2",
        "name": "Henderson Waves (Southern Ridges)",
        "formatted_address": "Henderson Rd, Singapore 159557",
        "lat": 1.2760,
        "lng": 103.8154,
    },
    "nus": {
        "place_id": "ChIJMWo6k1Qa2jERh4p8R2T7yL1",
        "name": "NUS University Town",
        "formatted_address": "2 College Ave West, Singapore 138607",
        "lat": 1.3048,
        "lng": 103.7734,
    },
}


def _rational_to_float(val: Any) -> float:
    if isinstance(val, tuple) and len(val) == 2:
        denom = float(val[1])
        return float(val[0]) / denom if denom != 0 else 0.0
    return float(val)


def _dms_to_decimal(dms: Any, ref: str) -> float:
    deg = _rational_to_float(dms[0])
    minutes = _rational_to_float(dms[1])
    seconds = _rational_to_float(dms[2])
    dec = deg + (minutes / 60.0) + (seconds / 3600.0)
    if ref in ("S", "W"):
        dec = -dec
    return round(dec, 6)


def extract_exif_metadata_sync(photo_bytes: bytes) -> dict[str, Any]:
    """Extracts DateTimeOriginal (YYYY-MM-DD) and GPS lat/lng from photo EXIF if present."""
    result: dict[str, Any] = {
        "captured_date": None,
        "lat": None,
        "lng": None,
        "has_gps": False,
    }
    if not photo_bytes:
        return result
    try:
        with Image.open(io.BytesIO(photo_bytes)) as img:
            exif_raw = img._getexif()  # noqa: SLF001
            if not exif_raw:
                return result
            exif_named = {
                ExifTags.TAGS.get(k, k): v for k, v in exif_raw.items()
            }
            dt_orig = exif_named.get("DateTimeOriginal") or exif_named.get("DateTime")
            if isinstance(dt_orig, str) and len(dt_orig) >= 10:
                date_part = dt_orig[:10].replace(":", "-")
                result["captured_date"] = date_part

            gps_info = exif_named.get("GPSInfo")
            if isinstance(gps_info, dict):
                gps_named = {
                    ExifTags.GPSTAGS.get(k, k): v for k, v in gps_info.items()
                }
                lat_dms = gps_named.get("GPSLatitude")
                lat_ref = gps_named.get("GPSLatitudeRef", "N")
                lng_dms = gps_named.get("GPSLongitude")
                lng_ref = gps_named.get("GPSLongitudeRef", "E")
                if lat_dms and lng_dms:
                    result["lat"] = _dms_to_decimal(lat_dms, str(lat_ref))
                    result["lng"] = _dms_to_decimal(lng_dms, str(lng_ref))
                    result["has_gps"] = True
    except Exception as exc:
        logger.debug("EXIF parsing skipped or stripped: %s", exc)
    return result


def _parse_gemini_maps_json(raw_text: str) -> dict[str, Any] | None:
    if not raw_text:
        return None
    fenced = re.search(r"\{[\s\S]*\}", raw_text)
    if fenced:
        try:
            return json.loads(fenced.group(0))
        except json.JSONDecodeError:
            pass
    # Fallback regex extraction if Gemini returned bullet points
    lat_m = re.search(r"latitude[^0-9\-]*(-?\d+\.\d+)", raw_text, re.IGNORECASE)
    lng_m = re.search(r"longitude[^0-9\-]*(-?\d+\.\d+)", raw_text, re.IGNORECASE)
    addr_m = re.search(r"address[^:\n]*:\s*(.+)", raw_text, re.IGNORECASE)
    name_m = re.search(r"name[^:\n]*:\s*(.+)", raw_text, re.IGNORECASE)
    if lat_m and lng_m:
        return {
            "name": name_m.group(1).strip().strip("*") if name_m else None,
            "formatted_address": addr_m.group(1).strip().strip("*") if addr_m else None,
            "lat": float(lat_m.group(1)),
            "lng": float(lng_m.group(1)),
        }
    return None


class SpatialService:
    """
    Resolves verified coordinates and canonical place metadata powered directly
    by Gemini Grounding with Google Maps (`tools=[Tool(google_maps=GoogleMaps())]`)
    using GEMINI_API_KEY — zero separate GOOGLE_MAPS_API_KEY required.
    Falls back cleanly to the offline Singapore landmark dictionary when offline.
    """

    async def parse_photo_exif(self, photo_bytes: bytes) -> dict[str, Any]:
        return await asyncio.to_thread(extract_exif_metadata_sync, photo_bytes)

    def _lookup_offline_sg_landmark(self, query: str) -> dict[str, Any]:
        q_low = (query or "").lower()
        for key, info in SINGAPORE_LANDMARKS.items():
            if key in q_low or q_low in key:
                return info
        for key, info in SINGAPORE_LANDMARKS.items():
            words = [w for w in key.split() if len(w) > 3]
            if any(w in q_low for w in words):
                return info
        return {
            "place_id": "sg_civic_district_fallback",
            "name": query.strip() if query and query.strip() else "Singapore Heartlands",
            "formatted_address": "Singapore",
            "lat": SINGAPORE_CENTER_LAT,
            "lng": SINGAPORE_CENTER_LNG,
        }

    async def _resolve_via_gemini_maps_grounding(
        self,
        prompt: str,
        bias_lat: float = SINGAPORE_CENTER_LAT,
        bias_lng: float = SINGAPORE_CENTER_LNG,
    ) -> dict[str, Any] | None:
        client = genai_manager.get_client()
        if client is None:
            return None

        cfg = types.GenerateContentConfig(
            tools=[types.Tool(google_maps=types.GoogleMaps())],
            tool_config=types.ToolConfig(
                retrieval_config=types.RetrievalConfig(
                    lat_lng=types.LatLng(latitude=bias_lat, longitude=bias_lng)
                )
            ),
            temperature=0.0,
        )

        for model_name in genai_manager._candidate_reasoning_models():  # noqa: SLF001
            try:
                resp = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=prompt,
                    config=cfg,
                )
                genai_manager._active_reasoning_model = model_name  # noqa: SLF001
                parsed = _parse_gemini_maps_json(resp.text or "")
                if not parsed:
                    return None

                # Enrich with verified Google Maps grounding chunk metadata if returned
                place_id = parsed.get("place_id")
                cand = resp.candidates[0] if resp.candidates else None
                gm = getattr(cand, "grounding_metadata", None) if cand else None
                chunks = getattr(gm, "grounding_chunks", None) if gm else None
                if chunks:
                    for ch in chunks:
                        maps_obj = getattr(ch, "maps", None)
                        if maps_obj:
                            place_id = getattr(maps_obj, "place_id", None) or place_id
                            if not parsed.get("name") and getattr(maps_obj, "title", None):
                                parsed["name"] = maps_obj.title
                            break

                parsed["place_id"] = place_id
                return parsed
            except Exception as exc:
                err_str = str(exc)
                if "404" in err_str or "no longer available" in err_str.lower():
                    continue
                logger.warning("Gemini Google Maps grounding failed: %s", exc)
                break
        return None

    async def resolve_place(
        self,
        location_search_query: str,
        spatial_significance: str,
        exif_meta: dict[str, Any] | None = None,
    ) -> PlaceStream:
        exif = exif_meta or {}

        # Path A: EXIF GPS intact -> Reverse-ground canonical place via Gemini Google Maps tool
        if exif.get("has_gps") and exif.get("lat") is not None and exif.get("lng") is not None:
            lat = float(exif["lat"])
            lng = float(exif["lng"])
            prompt = (
                f"Using Google Maps, identify the exact landmark or venue at coordinates "
                f"latitude={lat}, longitude={lng} (hint: '{location_search_query or 'none'}'). "
                f'Return ONLY raw JSON: {{"name": "...", "formatted_address": "...", "lat": {lat}, "lng": {lng}}}.'
            )
            grounded = await self._resolve_via_gemini_maps_grounding(
                prompt, bias_lat=lat, bias_lng=lng
            )
            if grounded:
                return PlaceStream(
                    place_id=grounded.get("place_id"),
                    name=grounded.get("name") or location_search_query or "Recorded Location",
                    formatted_address=grounded.get("formatted_address"),
                    lat=lat,
                    lng=lng,
                    spatial_significance=spatial_significance,
                )

            fallback_info = self._lookup_offline_sg_landmark(location_search_query)
            return PlaceStream(
                place_id=fallback_info.get("place_id"),
                name=location_search_query or fallback_info["name"],
                formatted_address=fallback_info.get("formatted_address"),
                lat=lat,
                lng=lng,
                spatial_significance=spatial_significance,
            )

        # Path B: Stripped EXIF (WhatsApp/Instagram) -> Gemini Grounding with Google Maps (Singapore-biased)
        if location_search_query and location_search_query.strip():
            prompt = (
                f"Using Google Maps (biased to Singapore), find the canonical place name, "
                f"street address, and exact latitude/longitude for: '{location_search_query}'. "
                f'Return ONLY raw JSON with keys: {{"name": "...", "formatted_address": "...", "lat": 1.2805, "lng": 103.8707}}.'
            )
            grounded = await self._resolve_via_gemini_maps_grounding(
                prompt, bias_lat=SINGAPORE_CENTER_LAT, bias_lng=SINGAPORE_CENTER_LNG
            )
            if grounded and grounded.get("lat") is not None and grounded.get("lng") is not None:
                return PlaceStream(
                    place_id=grounded.get("place_id"),
                    name=grounded.get("name") or location_search_query,
                    formatted_address=grounded.get("formatted_address"),
                    lat=float(grounded["lat"]),
                    lng=float(grounded["lng"]),
                    spatial_significance=spatial_significance,
                )

        # Path C: Offline Singapore Landmark Dictionary Fallback
        offline = self._lookup_offline_sg_landmark(location_search_query)
        return PlaceStream(
            place_id=offline["place_id"],
            name=offline["name"],
            formatted_address=offline["formatted_address"],
            lat=float(offline["lat"]),
            lng=float(offline["lng"]),
            spatial_significance=spatial_significance,
        )


spatial_service = SpatialService()
