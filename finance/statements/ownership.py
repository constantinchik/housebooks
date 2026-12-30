"""Exact custody checks and explicitly assumed bounds for printed display totals."""
from .model import ParseError

POLICY='wallet-ownership-v1'
ROUNDING_ASSUMPTION='Independent nearest-cent rounding of components and total, with unspecified tie handling'
ROUNDING_WARNING=('WARN: Underlying unrounded values and the actual rounding method are unavailable. '
                  'Consistency under assumed independent nearest-cent display rounding is not exact reconciliation.')


def reject(message,control):
    error=ParseError(message)
    error.control_failure=control
    raise error


def validate_ownership(ownership,summaries,start,end):
    """Never derive quantities, FX, values, costs or balancing events from prices."""
    holdings=ownership['holdings'];required={'CAD','BTC','ETH'}
    if not required<=holdings.keys() or not holdings.keys()<=required|{'USD'}:
        raise ParseError('Missing/unknown supported ownership component coverage')
    quantity_controls=[]
    for symbol in ('CAD','BTC','ETH'):
        owned=holdings[symbol]['values'];native=summaries[symbol]
        control={'component':symbol,'owned_units':owned['quantity_units'],'native_closing_units':native.closing,
                 'precision_dp':owned['precision'],'classification':'exact','policy_version':POLICY,
                 'period_start':start,'period_end':end}
        if owned['quantity_units']!=native.closing:
            control['classification']='rejected'
            reject('Owned '+symbol+' quantity disagrees with native closing units',control)
        quantity_controls.append(control)
    identities=sorted(holdings)
    # Exact zero custody plus a zero printed contribution establishes zero error
    # capacity. A displayed zero with nonzero custody can still have display error.
    rounding_components=[s for s in identities if s!='USD' and not
                         (holdings[s]['values']['quantity_units']==summaries[s].closing==0
                          and holdings[s]['values']['market_value_minor']==0)]
    display_controls=[];rejected=[]
    for total_index,total in enumerate(ownership['totals']):
        for column,key in enumerate(('market_value_minor','original_cost_minor')):
            components=[{'component':s,'printed_minor':holdings[s]['values'][key]} for s in identities]
            printed_sum=sum(c['printed_minor'] for c in components)
            residual=total['values'][column]-printed_sum
            market=key=='market_value_minor';rounded=rounding_components if market else []
            n=len(rounded);bound=(n+1)//2 if market else 0
            control={'column':key,'scope':'printed_display_addition','total_index':total_index,
                     'raw_printed_total':total['raw_values'][column],'printed_total_minor':total['values'][column],
                     'printed_component_sum_minor':printed_sum,'signed_residual_minor':residual,
                     'components':components,'component_identities':identities,'component_count':len(identities),
                     'potentially_rounded_components':rounded,'potentially_rounded_component_count':n,
                     'source_precision_dp':2,'bound_minor':bound,'policy_version':POLICY,
                     'period_start':start,'period_end':end,
                     'bound_rule':'2*abs(residual_minor)<=n+1' if market else 'residual_minor==0',
                     'assumption':ROUNDING_ASSUMPTION if market else None,
                     'classification':'exact','warning':None,'source_total_row':total['row']}
            if residual:
                if not market or 2*abs(residual)>n+1:
                    control['classification']='rejected'
                    rejected.append(control)
                else:control.update(classification='display_rounding_consistent',warning=ROUNDING_WARNING)
            display_controls.append(control)
    ownership['reconciliation']={'policy_version':POLICY,'native_quantities':quantity_controls,
                                'display_totals':display_controls}
    if rejected:
        first=rejected[0]
        reject('Printed ownership '+first['column']+' total disagrees with component controls',
               {**first,'native_quantities':quantity_controls,'display_totals':display_controls})
    return [c['warning'] for c in display_controls if c['warning']]
