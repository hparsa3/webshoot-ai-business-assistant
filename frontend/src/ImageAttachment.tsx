import React, { useEffect, useRef, useState } from 'react';
import { Icon } from './icons';

export function ImageAttachment({ image, onChange }: { image: File | null; onChange: (file: File | null) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!image) {
      setPreview('');
      if (input.current) input.current.value = '';
      return;
    }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [image]);
  return <div className="image-attachment">
    <label className="attach-photo">
      <Icon name="camera" size={18} /> Attach photo
      <input ref={input} type="file" accept=".jpg,.jpeg,.png,image/png,image/jpeg,image/jpg" onChange={e => onChange(e.target.files?.[0] ?? null)} />
    </label>
    <small>JPG, JPEG or PNG · up to 5 MB</small>
    {image && <div className="attachment-preview">
      {preview && <img src={preview} alt="Selected photo preview" />}
      <span>{image.name}</span>
      <button type="button" className="button secondary compact" onClick={() => onChange(null)}>Remove</button>
    </div>}
  </div>;
}
