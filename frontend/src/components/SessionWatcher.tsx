// Nevidljivi čuvar sesije (bez tajmera u zaglavlju). Kad server odbije zahtjev (403),
// provjerava se da li je sesija istekla; ako jeste, korisnik se vodi na prijavu s porukom.
// Odbijanje zbog nedostatka prava (sesija i dalje važi) se ignoriše - to rješava sama stranica.
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router';

import { resetSession, type Me } from '../api/auth';
import { api, setCsrfToken } from '../api/client';
import { subscribeForbidden } from '../lib/session';

const EXPIRED_NOTICE = 'Sesija je istekla zbog neaktivnosti. Prijavite se ponovo.';

export function SessionWatcher() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const checking = useRef(false);

  useEffect(() => subscribeForbidden(() => {
    if (checking.current) return;
    checking.current = true;
    api.get<Me>('/api/auth/me/')
      .then((me) => {
        if (me.authenticated) return;
        setCsrfToken(null);
        resetSession(qc, me);
        const next = window.location.pathname + window.location.search;   // stranica u trenutku isteka
        navigate(`/prijava?next=${encodeURIComponent(next)}`, { replace: true, state: { notice: EXPIRED_NOTICE } });
      })
      .catch(() => undefined)
      .finally(() => { checking.current = false; });
  }), [qc, navigate]);

  return null;
}
