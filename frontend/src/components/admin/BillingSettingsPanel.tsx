import React, { useEffect, useState } from 'react';
import { billingSettingsApi } from '../../services/salesApi';
import type { BillingSettingsDto } from '../../services/salesApi';
import { errorMessage } from '../../utils/salesFormat';
import { Field, Loading } from '../sales/SalesUi';
import { PhoneInput } from '../ui/FormInputs';

const lettersOnly = { 'data-kind': 'letters' } as React.InputHTMLAttributes<HTMLInputElement>;

/** Paramètres de facturation : TVA, délais, coordonnées de GTV imprimées sur les documents. */
export function BillingSettingsPanel({ onNotice, onError }: { onNotice: (m: string | null) => void; onError: (m: string | null) => void }) {
  const [form, setForm] = useState<BillingSettingsDto | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    billingSettingsApi.get().then(({ data }) => setForm(data)).catch((err) => onError(errorMessage(err, 'Paramètres indisponibles.')));
  }, [onError]);

  if (!form) return <Loading />;

  const company = (key: keyof BillingSettingsDto['companyInfo'], label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <Field label={label}>
      <input value={form.companyInfo[key]} onChange={(e) => setForm({ ...form, companyInfo: { ...form.companyInfo, [key]: e.target.value } })} className="form-control" {...props} />
    </Field>
  );

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    setSaving(true);
    onError(null);
    onNotice(null);
    try {
      setForm((await billingSettingsApi.save(form)).data);
      onNotice('Paramètres de facturation enregistrés. Ils s’appliquent aux prochains devis et factures.');
    } catch (err) {
      onError(errorMessage(err, 'Enregistrement impossible.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-5">
      <section className="surface-card space-y-4 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Règles</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Taux de TVA (%)" hint="Appliqué aux nouveaux devis (figé sur chaque devis)">
            <input type="number" min={0} max={100} step={0.01} value={form.tvaRate} onChange={(e) => setForm({ ...form, tvaRate: Number(e.target.value) })} className="form-control" />
          </Field>
          <Field label="Délai de paiement (jours)" hint="Échéance = date de facture + délai">
            <input type="number" min={0} max={365} value={form.paymentTermsDays} onChange={(e) => setForm({ ...form, paymentTermsDays: Number(e.target.value) })} className="form-control" />
          </Field>
          <Field label="Validité des devis (jours)">
            <input type="number" min={1} max={365} value={form.quoteValidityDays} onChange={(e) => setForm({ ...form, quoteValidityDays: Number(e.target.value) })} className="form-control" />
          </Field>
        </div>
        {form.tvaRate === 0 && <p className="text-xs text-amber-700">La TVA est à 0 % : renseignez le taux légal applicable avant d’émettre des factures.</p>}
      </section>

      <section className="surface-card space-y-4 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Coordonnées de GTV (en-tête des documents)</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {company('name', 'Raison sociale', { required: true, maxLength: 200 })}
          {company('email', 'E-mail', { type: 'email', maxLength: 150 })}
          {company('address', 'Adresse', { maxLength: 255 })}
          {company('city', 'Ville', { maxLength: 100, ...lettersOnly })}
          {company('country', 'Pays', { maxLength: 100, ...lettersOnly })}
          <Field label="Téléphone">
            <PhoneInput value={form.companyInfo.phone} onChange={(phone) => setForm({ ...form, companyInfo: { ...form.companyInfo, phone } })} />
          </Field>
          {company('taxId', 'NIF', { maxLength: 50 })}
          {company('rccm', 'RCCM', { maxLength: 50 })}
        </div>
        {company('bankDetails', 'Coordonnées bancaires (imprimées sur les factures)', { maxLength: 300, placeholder: 'Banque, IBAN / RIB' })}
      </section>

      <section className="surface-card space-y-4 p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Textes</h2>
        <Field label="Conditions par défaut des devis">
          <textarea rows={4} maxLength={5000} value={form.quoteConditions} onChange={(e) => setForm({ ...form, quoteConditions: e.target.value })} className="form-control" />
        </Field>
        <Field label="Mentions en pied de facture" hint="Mentions légales à faire valider par le comptable de GTV">
          <textarea rows={3} maxLength={1000} value={form.invoiceFooter} onChange={(e) => setForm({ ...form, invoiceFooter: e.target.value })} className="form-control" />
        </Field>
      </section>

      <div className="flex justify-end"><button type="submit" className="btn-primary" disabled={saving}>{saving ? 'Enregistrement…' : 'Enregistrer les paramètres'}</button></div>
    </form>
  );
}
