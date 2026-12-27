// Duotone request-card icons in the Kubai two-tone solid style (16 grid,
// light body plus brand accents), built with the kubai-icons duotone kit and
// exported with primary #FC8019; the kit derives the secondary #FECCA3 (the
// primary at 40% over white). The artwork is the kit reference examples
// (gift, wallet, soup, flame) plus a leaf carrying the kit off badge; the
// Kubai Icons License allows example icons in a product without credit.
// Brand tones come from the duotone-* classes in app.css, which read the
// theme tokens, so the icons follow the brand. Each icon is decorative
// (aria-hidden): the card text already names the action. Mask ids are
// namespaced per instance with useId so repeated icons never collide.

import { useId, type ReactElement } from 'react';

export type RequestIconName = 'gift' | 'wallet' | 'bowl' | 'flame' | 'leafOff';

export interface RequestIconProps {
  name: RequestIconName;
  className?: string;
  size?: number;
}

interface IconPartProps {
  uid: string;
}

function Gift() {
  return (
    <>
      <g transform="translate(8 8) scale(1.083) translate(-8 -8)">
        <path
          d={
            'M4.625 3.75A1.125 1.125 0 1 1 6.875 3.75A1.125 1.125 0 1 1 4.625 3.75ZM9.125 ' +
            '3.75A1.125 1.125 0 1 1 11.375 3.75A1.125 1.125 0 1 1 9.125 3.75Z'
          }
          fill="none"
          strokeWidth="1.154"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="duotone-stroke-a"/>
        <path
          d={
            'M7.25 4C7.25 3.586 7.586 3.25 8 3.25L8 3.25C8.414 3.25 8.75 3.586 8.75 4L8.75 ' +
            '4.75C8.75 5.164 8.414 5.5 8 5.5L8 5.5C7.586 5.5 7.25 5.164 7.25 4.75Z'
          }
          className="duotone-fill-a"/>
        <path
          d={
            'M2 7.75C2 7.557 2 7.086 2.293 6.793C2.586 6.5 3.057 6.5 3.25 6.5L12.75 6.5C12.943 ' +
            '6.5 13.414 6.5 13.707 6.793C14 7.086 14 7.557 14 7.75L14 7.75C14 7.943 14 8.414 ' +
            '13.707 8.707C13.414 9 12.943 9 12.75 9L3.25 9C3.057 9 2.586 9 2.293 8.707C2 8.414 ' +
            '2 7.943 2 7.75Z'
          }
          className="duotone-fill-b"/>
        <path
          d={
            'M3 11.6C3 11.057 3 10.586 3.293 10.293C3.586 10 4.057 10 4.6 10L11.4 10C11.943 10 ' +
            '12.414 10 12.707 10.293C13 10.586 13 11.057 13 11.6L13 11.6C13 12.415 13 13.121 ' +
            '12.561 13.561C12.121 14 11.415 14 10.6 14L5.4 14C4.585 14 3.879 14 3.439 13.561C3 ' +
            '13.121 3 12.415 3 11.6Z'
          }
          className="duotone-fill-b"/>
        <path d="M7.25 6.5L8.75 6.5L8.75 9L7.25 9Z" className="duotone-fill-a"/>
        <path d="M7.25 10L8.75 10L8.75 14L7.25 14Z" className="duotone-fill-a"/>
      </g>
    </>
  );
}

function Wallet({ uid }: IconPartProps) {
  return (
    <>
      <defs>
        <mask id={`${uid}-gap0`} maskUnits="userSpaceOnUse" x="-2" y="-2" width="20" height="20">
          <rect x="-2" y="-2" width="20" height="20" fill="#fff"/>
          <path
            d={
              'M1 7.4C1 5.171 1 3.757 1.879 2.879C2.757 2 4.171 2 6.4 2L9.6 2C11.829 2 13.243 ' +
              '2 14.121 2.879C15 3.757 15 5.171 15 7.4L15 8.6C15 10.829 15 12.243 14.121 ' +
              '13.121C13.243 14 11.829 14 9.6 14L6.4 14C4.171 14 2.757 14 1.879 13.121C1 ' +
              '12.243 1 10.829 1 8.6Z'
            }
            fill="#000"
            stroke="#000"
            strokeWidth="2"
            strokeLinejoin="round"/>
        </mask>
        <mask id={`${uid}-cut1`} maskUnits="userSpaceOnUse" x="-2" y="-2" width="20" height="20">
          <rect x="-2" y="-2" width="20" height="20" fill="#fff"/>
          <path d="M10.5 8A0.75 0.75 0 1 1 12 8A0.75 0.75 0 1 1 10.5 8Z" fill="#000"/>
        </mask>
      </defs>
      <path
        d={
          'M1 7.4C1 5.171 1 3.757 1.879 2.879C2.757 2 4.171 2 6.4 2L9.6 2C11.829 2 13.243 2 ' +
          '14.121 2.879C15 3.757 15 5.171 15 7.4L15 8.6C15 10.829 15 12.243 14.121 ' +
          '13.121C13.243 14 11.829 14 9.6 14L6.4 14C4.171 14 2.757 14 1.879 13.121C1 12.243 1 ' +
          '10.829 1 8.6Z'
        }
        className="duotone-fill-b"/>
      <g mask={`url(#${uid}-cut1)`}>
        <path
          d={
            'M9.5 8C9.5 7.034 10.284 6.25 11.25 6.25L12.25 6.25C13.216 6.25 14 7.034 14 8L14 ' +
            '8C14 8.966 13.216 9.75 12.25 9.75L11.25 9.75C10.284 9.75 9.5 8.966 9.5 8Z'
          }
          className="duotone-fill-a"/>
      </g>
    </>
  );
}

function Bowl() {
  return (
    <>
      <path
        d={
          'M1 7C1 6.448 1.448 6 2 6L14 6C14.552 6 15 6.448 15 7L15 7C15 10.866 11.866 14 8 ' +
          '14L8 14C4.134 14 1 10.866 1 7Z'
        }
        className="duotone-fill-b"/>
      <path
        d={
          'M4.875 2.625C4.875 2.28 5.155 2 5.5 2L5.5 2C5.845 2 6.125 2.28 6.125 2.625L6.125 ' +
          '4.375C6.125 4.72 5.845 5 5.5 5L5.5 5C5.155 5 4.875 4.72 4.875 4.375Z'
        }
        className="duotone-fill-a"/>
      <path
        d={
          'M7.375 2.625C7.375 2.28 7.655 2 8 2L8 2C8.345 2 8.625 2.28 8.625 2.625L8.625 ' +
          '4.375C8.625 4.72 8.345 5 8 5L8 5C7.655 5 7.375 4.72 7.375 4.375Z'
        }
        className="duotone-fill-a"/>
      <path
        d={
          'M9.875 2.625C9.875 2.28 10.155 2 10.5 2L10.5 2C10.845 2 11.125 2.28 11.125 ' +
          '2.625L11.125 4.375C11.125 4.72 10.845 5 10.5 5L10.5 5C10.155 5 9.875 4.72 9.875 ' +
          '4.375Z'
        }
        className="duotone-fill-a"/>
    </>
  );
}

function Flame() {
  return (
    <>
      <path
        d={
          'M5.422 2.786C5.826 1.739 6.024 1.225 6.487 1.182C6.95 1.139 7.24 1.608 7.83 ' +
          '2.562L8.446 3.558C8.84 4.195 9.089 4.597 9.495 4.691C9.9 4.786 10.301 4.533 10.935 ' +
          '4.135L11.272 3.923C11.944 3.501 12.293 3.281 12.602 3.449C12.91 3.617 12.916 4.029 ' +
          '12.927 4.822L12.999 9.929L12.986 10.369L12.935 10.807L12.844 11.238L12.717 ' +
          '11.659L12.552 12.068L12.353 12.46L12.12 12.833L11.854 13.185L11.559 13.512L11.236 ' +
          '13.811L10.889 14.081L10.518 14.319L10.129 14.524L9.722 14.694L9.303 14.827L8.873 ' +
          '14.923L8.436 14.981L7.996 15L7.557 14.98L7.12 14.922L6.691 14.825L6.271 ' +
          '14.692L5.865 14.521L5.475 14.316L5.106 14.077L4.758 13.807L4.436 13.507L4.141 ' +
          '13.179L3.876 12.828L3.644 12.454L3.445 12.061L3.281 11.652L3.154 11.231L3.064 ' +
          '10.8L3.013 10.362L3.001 9.922L3.027 9.483L3.092 9.047L3.195 8.619L3.335 8.201Z'
        }
        className="duotone-fill-b"/>
      <path
        d="M7.627 6.667A0.5 0.5 0 0 1 8.373 6.667L9.863 8.333A2.5 2.5 0 1 1 6.137 8.333Z"
        className="duotone-fill-a"/>
    </>
  );
}

function LeafOff({ uid }: IconPartProps) {
  return (
    <>
      <defs>
        <mask id={`${uid}-gap1`} maskUnits="userSpaceOnUse" x="-2" y="-2" width="20" height="20">
          <rect x="-2" y="-2" width="20" height="20" fill="#fff"/>
          <path
            d={
              'M4.6 10.687A8.385 8.385 0 0 1 13.375 1.912A0.75 0.75 0 0 1 14.088 2.625A8.385 ' +
              '8.385 0 0 1 5.313 11.4A0.75 0.75 0 0 1 4.6 10.687Z'
            }
            fill="#000"
            stroke="#000"
            strokeWidth="1.846"
            strokeLinejoin="round"/>
        </mask>
        <mask id={`${uid}-gap3`} maskUnits="userSpaceOnUse" x="-2" y="-2" width="20" height="20">
          <rect x="-2" y="-2" width="20" height="20" fill="#fff"/>
          <path
            d="M2.692 2.692L13.308 13.308"
            fill="none"
            stroke="#000"
            strokeWidth="3.231"
            strokeLinecap="round"
            strokeLinejoin="round"/>
        </mask>
      </defs>
      <g transform="translate(8 8) scale(1.083) translate(-8 -8)">
        <g mask={`url(#${uid}-gap3)`}>
          <g mask={`url(#${uid}-gap1)`}>
            <path
              d="M2.767 13.233L5.525 10.475"
              fill="none"
              strokeWidth="1.385"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="duotone-stroke-a"/>
          </g>
        </g>
        <g mask={`url(#${uid}-gap3)`}>
          <path
            d={
              'M4.6 10.687A8.385 8.385 0 0 1 13.375 1.912A0.75 0.75 0 0 1 14.088 2.625A8.385 ' +
              '8.385 0 0 1 5.313 11.4A0.75 0.75 0 0 1 4.6 10.687Z'
            }
            className="duotone-fill-b"/>
        </g>
        <g mask={`url(#${uid}-gap3)`}>
          <path
            d="M7.576 8.424L11.111 4.889"
            fill="none"
            strokeWidth="1.154"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="duotone-stroke-a"/>
        </g>
        <path
          d="M2.692 2.692L13.308 13.308"
          fill="none"
          strokeWidth="1.385"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="duotone-stroke-a"/>
      </g>
    </>
  );
}

const PARTS: Record<RequestIconName, (props: IconPartProps) => ReactElement> = {
  gift: Gift,
  wallet: Wallet,
  bowl: Bowl,
  flame: Flame,
  leafOff: LeafOff,
};

export function RequestIcon({ name, className, size = 20 }: RequestIconProps) {
  const uid = useId().replace(/:/g, '');
  const Part = PARTS[name];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      aria-hidden="true"
      className={className}
    >
      <Part uid={uid} />
    </svg>
  );
}
