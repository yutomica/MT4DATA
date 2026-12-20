"""Export an existing M1 HST to the current update's temporary workspace."""
import struct

import numpy as np
import pandas as pd

V401 = np.dtype([
    ('time', '<i8'), ('open', '<f8'), ('high', '<f8'), ('low', '<f8'),
    ('close', '<f8'), ('volume', '<i8'), ('spread', '<i4'), ('real_volume', '<i8'),
])


def export_m1(source, symbol, output):
    with source.open('rb') as stream:
        header = stream.read(148)
    if (len(header) != 148 or struct.unpack_from('<i', header)[0] != 401
            or header[68:80].split(b'\0')[0].decode('ascii') != symbol
            or struct.unpack_from('<i', header, 80)[0] != 1):
        raise ValueError(f'Unsupported baseline HST: {source}')
    size = source.stat().st_size - 148
    if size <= 0 or size % V401.itemsize:
        raise ValueError(f'Invalid baseline HST length: {source}')
    bars = np.memmap(source, mode='r', dtype=V401, offset=148)
    if np.any(np.diff(bars['time']) <= 0) or np.any(bars['time'] % 60):
        raise ValueError(f'Invalid baseline M1 timestamps: {source}')
    frame = pd.DataFrame({key: bars[key] for key in ('open', 'high', 'low', 'close', 'volume')})
    frame.insert(0, 'time', pd.to_datetime(bars['time'], unit='s').strftime('%Y.%m.%d %H:%M'))
    frame.to_csv(output, index=False, header=False, lineterminator='\n')
    return int(bars['time'][-1])
