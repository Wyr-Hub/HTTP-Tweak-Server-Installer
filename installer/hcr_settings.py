"""HCR 0.1.29 listener settings shared by install, exports and reconfiguration."""

DEFAULTS = {'max_download_frame': 16384, 'download_poll_timeout_seconds': 8,
            'diagnostics_interval_seconds': 0}


def validate(value=None):
    if value is None:
        return DEFAULTS.copy()
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError('Invalid hcr settings')
    result = {**DEFAULTS, **value}
    for key, number in result.items():
        if type(number) is not int:
            raise ValueError('hcr.' + key + ' must be an integer')
    if not 1 <= result['max_download_frame'] <= 262140:
        raise ValueError('hcr.max_download_frame must be within 1–262140 bytes')
    if not 1 <= result['download_poll_timeout_seconds'] <= 14:
        raise ValueError('hcr.download_poll_timeout_seconds must be within 1–14')
    interval = result['diagnostics_interval_seconds']
    if interval != 0 and not 10 <= interval <= 300:
        raise ValueError('hcr.diagnostics_interval_seconds must be 0 or within 10–300')
    return result
