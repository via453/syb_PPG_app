"""Unchanged V4 selector required by V5 lock policy."""
import numpy as np

def choose_expert(candidates,quality,edge_count,c):
    best=int(np.argmax(quality))
    selected=0;reason='default_highpass'
    if best==1 and quality[best]>c['switch_quality_ratio']*quality[0] and abs(candidates[best]-candidates[0])>c['minimum_disagreement_bpm']:
        selected=best;reason='spectral_evidence'
    if edge_count>=c['edge_consecutive_windows']:
        options=[j for j in [1,2] if candidates[j]<c['edge_alternative_max_bpm']]
        if options:
            alternative=max(options,key=lambda j:quality[j])
            if quality[alternative]>c['edge_quality_ratio']*quality[0]:
                selected=alternative;reason='upper_edge_guard'
    return selected,reason
