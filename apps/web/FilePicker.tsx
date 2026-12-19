import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";
import { Upload } from "lucide-react";
type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type">;
export default function FilePicker({ multiple, onChange, ...props }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [files, display] = useState<string[]>([]);
  const label =
    props["aria-label"] || (multiple ? "Выбрать файлы" : "Выбрать файл");
  useEffect(() => {
    const form = input.current?.form;
    const clear = () => display([]);
    form?.addEventListener("reset", clear);
    return () => form?.removeEventListener("reset", clear);
  }, []);
  return (
    <label className="filePicker">
      <span>
        <Upload aria-hidden="true" />
        {label}
      </span>
      <input
        {...props}
        type="file"
        aria-label={label}
        ref={input}
        multiple={multiple}
        onChange={(e) => {
          display([...(e.currentTarget.files || [])].map((f) => f.name));
          onChange?.(e);
        }}
      />
      <output aria-live="polite">
        {files.length
          ? files.join(", ")
          : multiple
            ? "Файлы не выбраны"
            : "Файл не выбран"}
      </output>
    </label>
  );
}
