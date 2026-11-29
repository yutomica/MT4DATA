"""Match native final-bar tick states to every observed source M1 OHLCV."""
import csv,io
from datetime import datetime,timezone
import numpy as np

def validate_m1(fixed, last, period, expected_m1):
    source_minutes=[]
    date_prefix=datetime.fromtimestamp(last,timezone.utc).strftime('%Y.%m.%d')
    with expected_m1.open('rb') as stream:
        start_byte=max(0,expected_m1.stat().st_size-131072);stream.seek(start_byte)
        if start_byte:stream.readline()
        minute_text=stream.read().decode('utf-8-sig')
    first_minute=next(csv.reader(io.StringIO(minute_text)))
    if int(datetime.strptime(first_minute[0]+' '+first_minute[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp())>last:raise ValueError('Source tail read does not cover full final bar')
    with io.StringIO(minute_text) as stream:
        for row in csv.reader(stream):
            if row[0]!=date_prefix:continue
            stamp=int(datetime.strptime(row[0]+' '+row[1],'%Y.%m.%d %H:%M').replace(tzinfo=timezone.utc).timestamp())
            if last<=stamp<last+period*60:source_minutes.append((stamp,list(map(float,row[2:]))))
    if list(np.unique(fixed['time']//60*60))!=[r[0] for r in source_minutes]:raise ValueError('Replay M1 coverage differs')
    volume=0;high=-float('inf');low=float('inf');compressed_closes=0
    for minute_index,(stamp,values) in enumerate(source_minutes):
        o,h,l,c,v=values;previous_volume=volume;volume+=v;high=max(high,h);low=min(low,l)
        ticks=fixed[fixed['time']//60*60==stamp]
        if ticks[0]['close']!=o:raise ValueError('Replay M1 open differs')
        coalesced_open=(ticks[0]['volume']==previous_volume+2 and ticks[0]['flag'] in (2,3))
        if (ticks[0]['volume']!=previous_volume+1 and not coalesced_open) or np.any(ticks['volume']>volume) or np.any(ticks['volume']<=previous_volume):raise ValueError('Replay cumulative M1 volume range differs')
        # MT4 can suppress a minute's closing state when its close is the next
        # minute's open. The next opening state then carries cumulative volume+1.
        end_state=ticks[-1];prices=ticks['close']
        if ticks[-1]['volume']!=volume or ticks[-1]['close']!=c:
            following=fixed[fixed['time']//60*60>stamp]
            if not len(following) or following[0]['close']!=c:raise ValueError('Replay minute close/volume bridge differs')
            if following[0]['volume']!=volume+1 and not (following[0]['volume']==volume+2 and following[0]['flag'] in (2,3)):raise ValueError('Replay minute volume bridge differs')
            compressed_closes+=1;end_state=following[0];prices=np.r_[prices,following[0]['close']]
        if prices.min()!=l or prices.max()!=h:raise ValueError('Replay M1 extrema differ')
        if end_state['high']!=high or end_state['low']!=low:raise ValueError('Replay cumulative M1 extrema differ')
    return len(source_minutes), compressed_closes
