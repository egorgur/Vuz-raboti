package soap

import (
	"encoding/xml"
	"errors"
	"strings"
)

// WSDL 1.1 службы, стиль document/literal wrapped, привязка SOAP 1.1 по HTTP.
// Политика OptimizedMimeSerialization сообщает клиентам, что служба принимает MTOM.
const wsdlTemplate = `<?xml version="1.0" encoding="UTF-8"?>
<definitions name="FileStoreService" targetNamespace="http://ris.sfu.ru/filestore"
    xmlns="http://schemas.xmlsoap.org/wsdl/"
    xmlns:soap="http://schemas.xmlsoap.org/wsdl/soap/"
    xmlns:tns="http://ris.sfu.ru/filestore"
    xmlns:xsd="http://www.w3.org/2001/XMLSchema"
    xmlns:xmime="http://www.w3.org/2005/05/xmlmime"
    xmlns:wsp="http://www.w3.org/ns/ws-policy"
    xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">
  <documentation>Служба накопления файлов. Все операции требуют HTTP Basic аутентификации.</documentation>
  <wsp:Policy wsu:Id="FileStorePortBinding_MTOM_Policy">
    <ns1:OptimizedMimeSerialization xmlns:ns1="http://schemas.xmlsoap.org/ws/2004/09/policy/optimizedmimeserialization" wsp:Optional="true"/>
  </wsp:Policy>
  <types>
    <xsd:schema targetNamespace="http://ris.sfu.ru/filestore" version="1.0">
      <xsd:element name="uploadFile" type="tns:uploadFile"/>
      <xsd:element name="uploadFileResponse" type="tns:uploadFileResponse"/>
      <xsd:element name="getLastFileInfo" type="tns:getLastFileInfo"/>
      <xsd:element name="getLastFileInfoResponse" type="tns:getLastFileInfoResponse"/>
      <xsd:element name="listFilesCsv" type="tns:listFilesCsv"/>
      <xsd:element name="listFilesCsvResponse" type="tns:listFilesCsvResponse"/>
      <xsd:element name="getUptime" type="tns:getUptime"/>
      <xsd:element name="getUptimeResponse" type="tns:getUptimeResponse"/>
      <xsd:complexType name="uploadFile">
        <xsd:sequence>
          <xsd:element name="fileName" type="xsd:string" minOccurs="0"/>
          <xsd:element name="content" type="xsd:base64Binary" minOccurs="0" xmime:expectedContentTypes="application/octet-stream"/>
          <xsd:element name="callbackUrl" type="xsd:string" minOccurs="0"/>
        </xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="uploadFileResponse">
        <xsd:sequence><xsd:element name="uploadId" type="xsd:string" minOccurs="0"/></xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="getLastFileInfo"><xsd:sequence/></xsd:complexType>
      <xsd:complexType name="getLastFileInfoResponse">
        <xsd:sequence><xsd:element name="fileInfo" type="tns:FileInfo" minOccurs="0"/></xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="FileInfo">
        <xsd:sequence>
          <xsd:element name="uploadId" type="xsd:string" minOccurs="0"/>
          <xsd:element name="owner" type="xsd:string" minOccurs="0"/>
          <xsd:element name="fileName" type="xsd:string" minOccurs="0"/>
          <xsd:element name="size" type="xsd:long"/>
          <xsd:element name="status" type="xsd:string" minOccurs="0"/>
          <xsd:element name="reason" type="xsd:string" minOccurs="0"/>
          <xsd:element name="receivedAt" type="xsd:string" minOccurs="0"/>
        </xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="listFilesCsv"><xsd:sequence/></xsd:complexType>
      <xsd:complexType name="listFilesCsvResponse">
        <xsd:sequence><xsd:element name="csv" type="xsd:base64Binary" minOccurs="0" xmime:expectedContentTypes="text/csv"/></xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="getUptime"><xsd:sequence/></xsd:complexType>
      <xsd:complexType name="getUptimeResponse">
        <xsd:sequence><xsd:element name="uptime" type="tns:UptimeInfo" minOccurs="0"/></xsd:sequence>
      </xsd:complexType>
      <xsd:complexType name="UptimeInfo">
        <xsd:sequence>
          <xsd:element name="startedAt" type="xsd:string" minOccurs="0"/>
          <xsd:element name="uptimeSeconds" type="xsd:long"/>
          <xsd:element name="status" type="xsd:string" minOccurs="0"/>
        </xsd:sequence>
      </xsd:complexType>
    </xsd:schema>
  </types>
  <message name="uploadFile"><part name="parameters" element="tns:uploadFile"/></message>
  <message name="uploadFileResponse"><part name="parameters" element="tns:uploadFileResponse"/></message>
  <message name="getLastFileInfo"><part name="parameters" element="tns:getLastFileInfo"/></message>
  <message name="getLastFileInfoResponse"><part name="parameters" element="tns:getLastFileInfoResponse"/></message>
  <message name="listFilesCsv"><part name="parameters" element="tns:listFilesCsv"/></message>
  <message name="listFilesCsvResponse"><part name="parameters" element="tns:listFilesCsvResponse"/></message>
  <message name="getUptime"><part name="parameters" element="tns:getUptime"/></message>
  <message name="getUptimeResponse"><part name="parameters" element="tns:getUptimeResponse"/></message>
  <portType name="FileStore">
    <operation name="uploadFile">
      <documentation>Принять один файл до 3 МБ (MTOM). Проверка асинхронная, итог уходит POST-запросом на callbackUrl.</documentation>
      <input message="tns:uploadFile"/><output message="tns:uploadFileResponse"/>
    </operation>
    <operation name="getLastFileInfo">
      <documentation>Сведения о последнем файле текущего пользователя.</documentation>
      <input message="tns:getLastFileInfo"/><output message="tns:getLastFileInfoResponse"/>
    </operation>
    <operation name="listFilesCsv">
      <documentation>Список всех файлов сервера в формате CSV (вложение MTOM, text/csv).</documentation>
      <input message="tns:listFilesCsv"/><output message="tns:listFilesCsvResponse"/>
    </operation>
    <operation name="getUptime">
      <documentation>Время запуска, аптайм и готовность сервера.</documentation>
      <input message="tns:getUptime"/><output message="tns:getUptimeResponse"/>
    </operation>
  </portType>
  <binding name="FileStorePortBinding" type="tns:FileStore">
    <wsp:PolicyReference URI="#FileStorePortBinding_MTOM_Policy"/>
    <soap:binding transport="http://schemas.xmlsoap.org/soap/http" style="document"/>
    <operation name="uploadFile"><soap:operation soapAction=""/>
      <input><soap:body use="literal"/></input><output><soap:body use="literal"/></output></operation>
    <operation name="getLastFileInfo"><soap:operation soapAction=""/>
      <input><soap:body use="literal"/></input><output><soap:body use="literal"/></output></operation>
    <operation name="listFilesCsv"><soap:operation soapAction=""/>
      <input><soap:body use="literal"/></input><output><soap:body use="literal"/></output></operation>
    <operation name="getUptime"><soap:operation soapAction=""/>
      <input><soap:body use="literal"/></input><output><soap:body use="literal"/></output></operation>
  </binding>
  <service name="FileStoreService">
    <port name="FileStorePort" binding="tns:FileStorePortBinding">
      <soap:address location="{{ADDRESS}}"/>
    </port>
  </service>
</definitions>
`

// WSDL возвращает описание службы с адресом, по которому к ней обратился клиент.
func WSDL(address string) []byte {
	return []byte(strings.Replace(wsdlTemplate, "{{ADDRESS}}", Escape(address), 1))
}

// WSDLInfo — то, что клиент берёт из WSDL: имя службы, операции и адрес точки доступа.
type WSDLInfo struct {
	Service    string
	Operations []string
	Address    string
}

func ParseWSDL(data []byte) (*WSDLInfo, error) {
	var d struct {
		XMLName  xml.Name `xml:"http://schemas.xmlsoap.org/wsdl/ definitions"`
		PortType struct {
			Ops []struct {
				Name string `xml:"name,attr"`
			} `xml:"http://schemas.xmlsoap.org/wsdl/ operation"`
		} `xml:"http://schemas.xmlsoap.org/wsdl/ portType"`
		Service struct {
			Name string `xml:"name,attr"`
			Port struct {
				Address struct {
					Location string `xml:"location,attr"`
				} `xml:"http://schemas.xmlsoap.org/wsdl/soap/ address"`
			} `xml:"http://schemas.xmlsoap.org/wsdl/ port"`
		} `xml:"http://schemas.xmlsoap.org/wsdl/ service"`
	}
	if err := xml.Unmarshal(data, &d); err != nil {
		return nil, err
	}
	info := &WSDLInfo{Service: d.Service.Name, Address: d.Service.Port.Address.Location}
	for _, op := range d.PortType.Ops {
		info.Operations = append(info.Operations, op.Name)
	}
	if info.Address == "" {
		return nil, errors.New("в WSDL нет soap:address")
	}
	return info, nil
}
