import AppKit
import CoreText
let url=URL(fileURLWithPath:"web/b.ttf")
CTFontManagerRegisterFontsForURL(url as CFURL,.process,nil)
let name=CTFontCopyPostScriptName(CTFontCreateWithGraphicsFont(CGFont(CGDataProvider(url:url as CFURL)!)!,300,nil,nil)) as String
for (n,scale) in [(16,1),(16,2),(32,1),(32,2),(128,1),(128,2),(256,1),(256,2),(512,1),(512,2)]{
 let px=n*scale
 let img=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:px,pixelsHigh:px,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
 NSGraphicsContext.saveGraphicsState()
 NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:img)
 NSGraphicsContext.current!.cgContext.scaleBy(x:CGFloat(px)/1024,y:CGFloat(px)/1024)
 NSColor(srgbRed:190/255,green:38/255,blue:22/255,alpha:1).setFill()
 NSBezierPath(roundedRect:NSRect(x:74,y:74,width:876,height:876),xRadius:192,yRadius:192).fill()
 let cream=NSColor(srgbRed:243/255,green:240/255,blue:231/255,alpha:1)
 let text=NSAttributedString(string:"av",attributes:[.font:NSFont(name:name,size:634)!, .foregroundColor:cream,.kern:-48])
 text.draw(at:NSPoint(x:(1024-text.size().width)/2-24,y: (1024-text.size().height)/2+58))
 NSGraphicsContext.restoreGraphicsState()
 let suffix=scale==1 ? "" : "@2x"
 try img.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"avmapper.iconset/icon_\(n)x\(n)\(suffix).png"))
}
