import { useRef, useState, type PointerEvent } from "react";
import t from "../../i18n/i18n";
import { Focusable, GamepadButton } from "@decky/ui";
import { DeckyRow } from "./DeckyFrontendLib";

export type TdpRange = [minimum: number, start: number, maximum: number];

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
const handles = [0, 1, 2] as const;
const colors = ["#a9bad1", "#67d9fc", "#a9bad1"];

const keys: Record<string, GamepadButton | undefined> = {
  ArrowLeft: GamepadButton.DIR_LEFT, ArrowRight: GamepadButton.DIR_RIGHT,
  ArrowUp: GamepadButton.DIR_UP, ArrowDown: GamepadButton.DIR_DOWN,
  Enter: GamepadButton.OK, " ": GamepadButton.OK, Escape: GamepadButton.CANCEL,
};

type Props = {
  label: string;
  min: number;
  max: number;
  values: TdpRange;
  onChange: (values: TdpRange) => void;
};

export function AutoTdpRangeSlider({ label, min, max, values, onChange }: Props) {
  const track = useRef<HTMLDivElement>(null);
  const drag = useRef<{ index: number; pointer: number; offset: number }>();
  const [focused, setFocused] = useState(false);
  const [selected, setSelected] = useState(0);
  const [draft, setDraft] = useState<number>();
  const editing = draft !== undefined;
  const labels = [t("AUTO_TDP_MIN", "Minimum"), t("AUTO_TDP_START", "Starting"), t("AUTO_TDP_MAX", "Maximum")];

  const percent = (value: number) => ((value - min) / (max - min)) * 100;
  const lower = (index: number) => values[index - 1] ?? min;
  const upper = (index: number) => values[index + 1] ?? max;

  const update = (index: number, value: number) => {
    if (!Number.isFinite(value)) return;
    const nextValue = clamp(Math.round(value), lower(index), upper(index));
    if (nextValue === values[index]) return;
    const next: TdpRange = [...values];
    next[index] = nextValue;
    onChange(next);
  };

  const shown: TdpRange = [...values];
  if (editing) shown[selected] = clamp(draft, lower(selected), upper(selected));

  const blur = () => {
    setFocused(false);
    setDraft(undefined);
  };

  const press = (button: GamepadButton, repeat = false) => {
    if (drag.current) return false;
    if (button === GamepadButton.OK) {
      if (repeat) return true;
      if (editing) {
        update(selected, shown[selected]);
        setDraft(undefined);
      } else {
        setDraft(values[selected]);
      }
      return true;
    }
    if (button === GamepadButton.CANCEL && editing) {
      setDraft(undefined);
      return true;
    }
    const forward = button === GamepadButton.DIR_RIGHT || button === GamepadButton.DIR_DOWN;
    const back = button === GamepadButton.DIR_LEFT || button === GamepadButton.DIR_UP;
    if (!forward && !back) return false;
    if (editing) {
      if (button === GamepadButton.DIR_LEFT || button === GamepadButton.DIR_RIGHT) {
        setDraft(value => clamp((value ?? values[selected]) + (forward ? 1 : -1), lower(selected), upper(selected)));
      }
      return true;
    }
    const next = selected + (forward ? 1 : -1);
    if (next < 0 || next >= handles.length) return false;
    setSelected(next);
    return true;
  };

  // Steam consumes a handled action when the callback returns true. Let
  // unhandled directions bubble so navigation can leave either end.
  const gamepad = (event: CustomEvent<{ button: number; is_repeat?: boolean }>) => {
    if (!press(event.detail.button, event.detail.is_repeat)) return false;
    event.stopPropagation();
    event.preventDefault();
    return true;
  };

  const movePointer = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    const rect = track.current?.getBoundingClientRect();
    if (!rect?.width || current?.pointer !== event.pointerId) return;
    const fraction = (event.clientX - current.offset - rect.left) / rect.width;
    update(current.index, Math.round(min + fraction * (max - min)));
  };

  const accent = editing ? "#67d9fc" : "#fff";
  const action = editing ? t("AUTO_TDP_DONE", "Done") : t("AUTO_TDP_ADJUST", "Adjust");
  return (
    <DeckyRow>
      <Focusable
        tabIndex={0}
        role="slider"
        aria-label={`${label} ${labels[selected]}`}
        aria-valuemin={lower(selected)}
        aria-valuemax={upper(selected)}
        aria-valuenow={shown[selected]}
        aria-valuetext={`${shown[selected]} W`}
        onGamepadFocus={() => setFocused(true)}
        onGamepadBlur={blur}
        onFocus={() => setFocused(true)}
        onBlur={blur}
        onOKActionDescription={action}
        onOKButton={gamepad}
        onCancelButton={editing ? gamepad : undefined}
        onGamepadDirection={gamepad}
        onKeyDown={event => {
          const button = keys[event.key];
          if (button === undefined || !press(button, event.repeat)) return;
          event.stopPropagation();
          event.preventDefault();
        }}
        style={{ padding: "8px 4px", borderRadius: 5 }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span>{label}</span>
          {focused && <span style={{ fontSize: 12, color: accent }}>Ⓐ {action}</span>}
        </div>
        <div style={{ margin: "6px 17px" }}>
          <div ref={track} style={{ position: "relative", height: 62 }}>
            <div style={{ position: "absolute", top: 30, width: "100%", height: 4, borderRadius: 2, background: "#556274" }} />
            <div style={{ position: "absolute", top: 30, left: `${percent(shown[0])}%`, width: `${percent(shown[2]) - percent(shown[0])}%`, height: 4, background: "#67d9fc" }} />
            {handles.map((index) => (
              <div
                key={index}
                aria-hidden="true"
                style={{
                  position: "absolute", left: `${percent(shown[index])}%`, top: index * 20,
                  width: 34, height: 20, transform: "translateX(-50%)", display: "grid", placeItems: "center",
                  touchAction: "none", cursor: "ew-resize",
                }}
                onPointerDown={(event) => {
                  if (drag.current || !event.isPrimary || event.button !== 0) return;
                  event.preventDefault();
                  const rect = event.currentTarget.getBoundingClientRect();
                  setDraft(undefined);
                setSelected(index);
                drag.current = { index, pointer: event.pointerId, offset: event.clientX - rect.left - rect.width / 2 };
                  event.currentTarget.setPointerCapture(event.pointerId);
                }}
                onPointerMove={movePointer}
                onPointerUp={movePointer}
                onLostPointerCapture={() => { drag.current = undefined; }}
              >
                <div style={{
                  width: 10, height: 18, borderRadius: 4, background: focused && selected === index ? accent : colors[index],
                  boxShadow: focused && selected === index ? `0 0 0 2px #182330, 0 0 0 4px ${accent}` : "0 0 0 1px #182330",
                }} />
              </div>
            ))}
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 4 }}>
          {handles.map(index => {
            const active = focused && selected === index;
            return (
              <div key={index} style={{
                textAlign: "center", padding: "4px 0", borderRadius: 4, fontSize: 12,
                background: active ? accent : "#222d3a", color: active ? "#142332" : colors[index],
              }}>
                <div>{labels[index]}</div>
                <div style={{ fontWeight: 600, fontSize: 15 }}>
                  {active && editing && "‹ "}{shown[index]} W{active && editing && " ›"}
                </div>
              </div>
            );
          })}
        </div>
      </Focusable>
    </DeckyRow>
  );
}
