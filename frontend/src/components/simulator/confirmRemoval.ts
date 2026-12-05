import { confirmAction } from '../ui/ConfirmDialog';

export const confirmRemoval = (label: string) => confirmAction({
  message: `Voulez-vous vraiment retirer « ${label} » du plan média ?`,
  confirmLabel: 'Retirer',
});
