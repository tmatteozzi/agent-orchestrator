import {
  IconBulb,
  IconHeartHandshake,
  IconScale,
  IconSpeakerphone,
  IconUserPlus,
  IconUsersGroup,
  type Icon,
} from "@tabler/icons-react";

export type Discipline = {
  id: string;
  label: string;
  short?: string;
  description: string;
  icon: Icon;
};

// mock: local-only catalog of subdisciplines
export const SUBDISCIPLINES: Discipline[] = [
  {
    id: "marketing",
    label: "Marketing",
    description: "Borradores de copy publicitario",
    icon: IconSpeakerphone,
  },
  {
    id: "legal",
    label: "Legal",
    description: "Checklists de requisitos legales",
    icon: IconScale,
  },
  {
    id: "crm",
    label: "CRM",
    description: "Definición de segmentos de clientes",
    icon: IconUsersGroup,
  },
  {
    id: "bm",
    label: "Modelo de Negocio",
    short: "BM",
    description: "Esquemas de propuesta de valor",
    icon: IconBulb,
  },
  {
    id: "cx",
    label: "Éxito del Cliente",
    short: "CX",
    description: "Seguimiento y experiencia del cliente",
    icon: IconHeartHandshake,
  },
  {
    id: "ac",
    label: "Adquisición de Clientes",
    short: "AC",
    description: "Captación de nuevos clientes",
    icon: IconUserPlus,
  },
];
