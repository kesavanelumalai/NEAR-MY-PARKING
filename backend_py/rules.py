"""Checks for parking details, shared by the owner and admin pages."""
import math


def parking_problem(location, address, vehicle_type, mobile, alt_mobile, price, map_link):
    """Return a message the user can understand, or None if everything is fine."""
    if not str(location or "").strip():
        return "Location is required"
    if not str(vehicle_type or "").strip():
        return "Vehicle type is required"
    for label, value in (("Location", location), ("Address", address), ("Vehicle type", vehicle_type),
                         ("Mobile number", mobile), ("Alternate number", alt_mobile)):
        if value and len(str(value)) > 255:
            return label + " is too long (255 characters maximum)"
    if price is not None and (not math.isfinite(price) or price < 0):
        return "Price must be 0 or more"
    if map_link and len(map_link) > 2000:
        return "Map link is too long. Use the short link from the Share button in Google Maps"
    return None
